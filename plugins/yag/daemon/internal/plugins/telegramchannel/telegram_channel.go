package telegramchannel

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"

	"github.com/go-telegram/bot"
	"github.com/go-telegram/bot/models"

	telegramify "github.com/barbashov/telegramify-markdown-go"
	"github.com/iknyazkov/yag/pkg/gateway"
	"github.com/iknyazkov/yag/pkg/plugin"
)

const (
	pluginName     = "telegram-channel"
	defaultSession = "default"

	pollTimeout = time.Minute

	systemControlName = "system-control"

	requestPermission = "requestPermissions"
)

var (
	requestPermissionsDeny  = requestPermission + "_denied"
	requestPermissionsAllow = requestPermission + "_allow"
)

type config struct {
	TelegramBotToken string `json:"telegram_bot_token"`
	SocksProxy       string `json:"socks_proxy"`
}

type TelegramChannelPlugin struct {
	gatewayAddress string
	gatewayClient  *http.Client

	mu            sync.Mutex
	bot           *bot.Bot
	chatID        int64
	activeSession string

	callbackProcessor *CallbackProcessor

	logger *log.Logger
}

func NewTelegramChannelPlugin(gatewayAddress string) *TelegramChannelPlugin {
	return &TelegramChannelPlugin{
		gatewayAddress:    gatewayAddress,
		gatewayClient:     newGatewayClient(),
		activeSession:     defaultSession,
		callbackProcessor: NewCallbackProcessor(),
	}
}

func (p *TelegramChannelPlugin) Name() string {
	return pluginName
}

func (p *TelegramChannelPlugin) OnAttach() error {
	return nil
}

func (p *TelegramChannelPlugin) OnGatewayStart(ctx context.Context) error {
	request := gateway.SendParameters{
		Name:    systemControlName,
		Payload: RequestInput{Request: ConfigRequest}.PayloadMessage(),
	}
	answer, err := sendMessageToGateway(p.gatewayClient, p.gatewayAddress, request)
	if err != nil {
		return fmt.Errorf("failed to request config from %s: %w", systemControlName, err)
	}

	settings := new(config)
	if err := json.Unmarshal(answer.Message, settings); err != nil {
		return fmt.Errorf("failed to decode %s config: %w", systemControlName, err)
	}

	if settings.TelegramBotToken == "" {
		return errors.New("TELEGRAM_BOT_TOKEN is empty in ~/.config/yag/.env, telegram bot is not started")
	}

	p.activeSession = getLastActiveSession(p.gatewayClient, p.gatewayAddress)

	instance, err := p.buildBot(settings)
	if err != nil {
		return err
	}

	_, err = instance.SetMyCommands(ctx, &bot.SetMyCommandsParams{
		Commands: []models.BotCommand{
			{Command: "new", Description: "create session: /new <name> <dir> <command...>"},
			{Command: "kill", Description: "kill session: /kill <name>"},
			{Command: "list", Description: "list yag sessions"},
			{Command: "screen", Description: "show active session screen"},
			{Command: "pick", Description: "pick active session"},
			{Command: "reboot", Description: "restart the gateway"},
			{Command: "version", Description: "show gateway version"},
		},
	})
	if err != nil {
		return fmt.Errorf("failed to set telegram commands: %w", err)
	}

	p.mu.Lock()
	p.bot = instance
	p.mu.Unlock()

	go instance.Start(ctx)

	return nil
}

func (p *TelegramChannelPlugin) buildBot(settings *config) (*bot.Bot, error) {
	options := []bot.Option{
		bot.WithDefaultHandler(p.handleUpdate),
	}
	if settings.SocksProxy != "" {
		proxyValue := settings.SocksProxy
		if !strings.Contains(proxyValue, "://") {
			proxyValue = "socks5://" + proxyValue
		}

		proxyURL, err := url.Parse(proxyValue)
		if err != nil {
			return nil, fmt.Errorf("invalid SOCKS_PROXY %q: %w", settings.SocksProxy, err)
		}

		options = append(options, bot.WithHTTPClient(pollTimeout, &http.Client{
			Timeout: pollTimeout,
			Transport: &http.Transport{
				Proxy: http.ProxyURL(proxyURL),
			},
		}))
	}

	instance, err := bot.New(settings.TelegramBotToken, options...)
	if err != nil {
		return nil, fmt.Errorf("failed to create telegram bot: %w", err)
	}

	return instance, nil
}

func (p *TelegramChannelPlugin) Tick(parameters plugin.TickParameters) error {
	return nil
}

func (p *TelegramChannelPlugin) SendMessage(payload plugin.PayloadMessage) (*plugin.PayloadMessage, error) {
	p.mu.Lock()
	instance, chatID, session := p.bot, p.chatID, p.activeSession
	p.mu.Unlock()

	if instance == nil {
		return nil, errors.New("telegram bot is not started")
	}

	if chatID == 0 {
		var err error
		chatID, err = getChatIDFromCache(p.gatewayClient, p.gatewayAddress)
		if err != nil {
			return nil, fmt.Errorf("no incoming chat yet, nobody has written to the bot. %w", err)
		}
	}

	var message struct {
		ID                  string `json:"id"`
		IsPermissionRequest bool   `json:"is_permission_request"`
		Content             string `json:"text"`
	}

	err := json.Unmarshal(payload.Message, &message)
	if err != nil {
		return nil, err
	}

	chunks := telegramify.RenderChunks(message.Content, telegramify.DefaultMaxLength)
	for index, chunk := range chunks {
		params := &bot.SendMessageParams{
			ChatID:    chatID,
			Text:      chunk.MarkdownV2,
			ParseMode: models.ParseModeMarkdown,
		}

		if index == len(chunks)-1 && message.IsPermissionRequest {
			params.ReplyMarkup = models.InlineKeyboardMarkup{
				InlineKeyboard: [][]models.InlineKeyboardButton{
					p.callbackProcessor.AddVariants(
						&Variant{
							Label:  "✅",
							Name:   "permissions_allow",
							Domain: "permissions",
							Value:  "allow",
							CallbackFunc: func(variant *Variant) (string, error) {
								err := allowPermission(p.gatewayClient, p.gatewayAddress, session)
								if err != nil {
									return "", err
								}

								return chunk.MarkdownV2 + "\n" + "✅ gratned", nil
							},
						},
						&Variant{
							Label:  "❌",
							Name:   "permissions_deny",
							Domain: "permissions",
							Value:  "deny",
							CallbackFunc: func(variant *Variant) (string, error) {
								err := denyPermission(p.gatewayClient, p.gatewayAddress, session)
								if err != nil {
									return "", err
								}

								return chunk.MarkdownV2 + "\n" + "❌ deny", nil
							},
						},
					),
				},
			}
		}

		_, err = instance.SendMessage(context.Background(), params)
	}

	return nil, err
}

// Private methods

func getChatIDFromCache(client *http.Client, address string) (int64, error) {
	request := gateway.SendParameters{
		Name:    systemControlName,
		Payload: RequestInput{Request: StateRequest}.PayloadMessage(),
	}
	answer, err := sendMessageToGateway(client, address, request)
	if err != nil {
		return 0, err
	}

	var state struct {
		ChatID int64 `json:"tg_chat_id"`
	}

	json.Unmarshal(answer.Message, &state)
	if state.ChatID == 0 {
		return 0, errors.New("chat id was not found")
	}

	return state.ChatID, nil
}

func saveChatIDToCache(client *http.Client, address string, chatID int64) error {
	request := gateway.SendParameters{
		Name:    systemControlName,
		Payload: RequestInput{Request: SaveChatIDRequest, ChatID: chatID}.PayloadMessage(),
	}
	_, err := sendMessageToGateway(client, address, request)
	return err
}

func getLastActiveSession(client *http.Client, address string) string {
	request := gateway.SendParameters{
		Name:    systemControlName,
		Payload: RequestInput{Request: StateRequest}.PayloadMessage(),
	}
	answer, err := sendMessageToGateway(client, address, request)
	if err != nil {
		return ""
	}

	var state struct {
		LastActiveSession string `json:"last_interacted_panel"`
	}

	json.Unmarshal(answer.Message, &state)
	return state.LastActiveSession
}

func saveSession(client *http.Client, address string, session string) error {
	request := gateway.SendParameters{
		Name:    systemControlName,
		Payload: RequestInput{Request: SaveLastInteractedPanel, LastInteractedPanel: session}.PayloadMessage(),
	}
	_, err := sendMessageToGateway(client, address, request)
	return err
}

func sendMessageToGateway(client *http.Client, address string, request gateway.SendParameters) (*plugin.PayloadMessage, error) {
	rawParameters, err := json.Marshal(request)
	if err != nil {
		return nil, err
	}

	response, err := client.Post(address, "application/json", bytes.NewReader(rawParameters))
	if err != nil {
		return nil, fmt.Errorf("gateway request failed: %w", err)
	}
	defer response.Body.Close()

	body, err := io.ReadAll(response.Body)
	if err != nil {
		return nil, fmt.Errorf("failed to read gateway response: %w", err)
	}

	if response.StatusCode >= http.StatusBadRequest {
		return nil, fmt.Errorf("gateway %s failed with status %d: %s", request.Name, response.StatusCode, body)
	}

	answer := new(plugin.PayloadMessage)
	if err := json.Unmarshal(body, answer); err != nil {
		return nil, fmt.Errorf("failed to decode gateway response: %w", err)
	}

	return answer, nil
}

func (p *TelegramChannelPlugin) processingCallbacks(ctx context.Context, b *bot.Bot, query *models.CallbackQuery) {
	answerCallback := func(text string) {
		_, _ = b.AnswerCallbackQuery(ctx, &bot.AnswerCallbackQueryParams{
			CallbackQueryID: query.ID,
			Text:            text,
		})
	}

	name, found := strings.CutPrefix(query.Data, pickCallbackPrefix)
	if !found || name == "" {
		answerCallback("error: unknown callback")
		return
	}

	if !p.sessionAlive(name) {
		p.editPickMessage(ctx, b, query, fmt.Sprintf("error: can't find session %s", name))
		answerCallback("error: can't find session")
		return
	}

	p.mu.Lock()
	p.activeSession = name
	p.mu.Unlock()

	saveSession(p.gatewayClient, p.gatewayAddress, name)

	p.editPickMessage(ctx, b, query, "active: "+name)
}
