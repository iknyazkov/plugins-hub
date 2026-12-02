package telegramchannel

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	telegramify "github.com/barbashov/telegramify-markdown-go"
	"github.com/go-telegram/bot"
	"github.com/go-telegram/bot/models"
	"github.com/iknyazkov/yag/pkg/gateway"
)

const (
	tmuxControlName = "tmux-control"

	pickCallbackPrefix = "pick:"

	maxMessageParts   = 10
	telegramTextLimit = 4096
)

func (p *TelegramChannelPlugin) handleUpdate(ctx context.Context, b *bot.Bot, update *models.Update) {
	if update.CallbackQuery != nil && p.callbackProcessor.CanHandle(update.CallbackQuery.Data) {
		p.handleCallback(ctx, b, update.CallbackQuery)
		return
	}

	if update.CallbackQuery != nil {
		p.handlePick(ctx, b, update.CallbackQuery)
		return
	}

	if update.Message == nil {
		return
	}

	p.mu.Lock()
	p.chatID = update.Message.Chat.ID
	p.mu.Unlock()

	saveChatIDToCache(p.gatewayClient, p.gatewayAddress, update.Message.Chat.ID)

	text := strings.TrimSpace(update.Message.Text)
	if text == "" {
		return
	}

	chatID := update.Message.Chat.ID

	switch {
	case text == "/list":
		p.replyList(ctx, b, chatID)
	case text == "/screen":
		p.replyScreen(ctx, b, chatID)
	case text == "/pick":
		p.replyPick(ctx, b, chatID)
	case text == "/new" || strings.HasPrefix(text, "/new "):
		p.replyNew(ctx, b, chatID, strings.TrimSpace(strings.TrimPrefix(text, "/new")))
	case text == "/kill" || strings.HasPrefix(text, "/kill "):
		p.replyKill(ctx, b, chatID, strings.TrimSpace(strings.TrimPrefix(text, "/kill")))
	case text == "/reboot":
		p.replyReboot(ctx, b, chatID)
	case text == "/version":
		p.replyVersion(ctx, b, chatID)
	default:
		p.forwardText(ctx, b, chatID, text)
	}
}

func (p *TelegramChannelPlugin) replyList(ctx context.Context, b *bot.Bot, chatID int64) {
	answer, err := p.requestGateway(tmuxControlName, tmuxRequest{Action: "list"})
	if err != nil {
		p.reply(ctx, b, chatID, fmt.Sprintf("error: %v", err))
		return
	}

	panes := make([]paneEntry, 0)
	if err := json.Unmarshal(answer.Message, &panes); err != nil {
		p.reply(ctx, b, chatID, fmt.Sprintf("error: failed to decode session list: %v", err))
		return
	}

	if len(panes) == 0 {
		p.reply(ctx, b, chatID, "no sessions")
		return
	}

	lines := make([]string, 0, len(panes))
	for _, pane := range panes {
		lines = append(lines, fmt.Sprintf("%s · %s · %s", pane.SessionName, pane.Command, pane.Title))
	}

	p.reply(ctx, b, chatID, strings.Join(lines, "\n"))
}

func (p *TelegramChannelPlugin) replyNew(ctx context.Context, b *bot.Bot, chatID int64, args string) {
	parts := strings.Fields(args)
	if len(parts) < 3 {
		p.reply(ctx, b, chatID, "usage: /new <name> <dir> <command...>")
		return
	}

	request := tmuxRequest{
		Action:  "new-session",
		Name:    parts[0],
		Dir:     expandHome(parts[1]),
		Command: strings.Join(parts[2:], " "),
	}

	if _, err := p.requestGateway(tmuxControlName, request); err != nil {
		p.reply(ctx, b, chatID, fmt.Sprintf("error: %v", err))
		return
	}

	p.mu.Lock()
	p.activeSession = request.Name
	p.mu.Unlock()

	saveSession(p.gatewayClient, p.gatewayAddress, request.Name)

	p.reply(ctx, b, chatID, fmt.Sprintf("session %s created and active", request.Name))
}

func (p *TelegramChannelPlugin) replyKill(ctx context.Context, b *bot.Bot, chatID int64, args string) {
	name := strings.TrimSpace(args)
	if name == "" {
		p.reply(ctx, b, chatID, "usage: /kill <name>")
		return
	}

	if _, err := p.requestGateway(tmuxControlName, tmuxRequest{Action: "kill-session", Name: name}); err != nil {
		p.reply(ctx, b, chatID, fmt.Sprintf("error: %v", err))
		return
	}

	p.mu.Lock()
	if p.activeSession == name {
		p.activeSession = defaultSession
	}
	p.mu.Unlock()

	p.reply(ctx, b, chatID, fmt.Sprintf("session %s killed", name))
}

func (p *TelegramChannelPlugin) forwardText(ctx context.Context, b *bot.Bot, chatID int64, text string) {
	if stripped, ok := strings.CutPrefix(text, "$ "); ok {
		text = stripped
	}

	p.mu.Lock()
	target := p.activeSession
	p.mu.Unlock()

	_, err := p.requestGateway(tmuxControlName, tmuxRequest{Action: "send", Target: target, Text: text})
	if err != nil {
		p.reply(ctx, b, chatID, fmt.Sprintf("error: %v", err))
	}
}

func (p *TelegramChannelPlugin) replyReboot(ctx context.Context, b *bot.Bot, chatID int64) {
	p.reply(ctx, b, chatID, "rebooting...")

	go func() {
		_, _ = p.requestGateway(systemControlName, tmuxRequest{Action: "reboot"})
	}()
}

func (p *TelegramChannelPlugin) replyVersion(ctx context.Context, b *bot.Bot, chatID int64) {
	request := gateway.SendParameters{
		Name:    systemControlName,
		Payload: RequestInput{Request: VersionRequest}.PayloadMessage(),
	}
	answer, err := sendMessageToGateway(p.gatewayClient, p.gatewayAddress, request)
	if err != nil {
		p.logger.Println(err)
		return
	}

	var version struct {
		Version string `json:"version"`
	}

	json.Unmarshal(answer.Message, &version)
	p.reply(ctx, b, chatID, "yag "+version.Version)
}

func (p *TelegramChannelPlugin) reply(ctx context.Context, b *bot.Bot, chatID int64, text string) {
	_, err := b.SendMessage(ctx, &bot.SendMessageParams{
		ChatID: chatID,
		Text:   text,
	})
	if err != nil {
		fmt.Printf("telegramchannel: failed to reply to chat %d: %v\n", chatID, err)
	}
}

func (p *TelegramChannelPlugin) replyScreen(ctx context.Context, b *bot.Bot, chatID int64) {
	p.mu.Lock()
	target := p.activeSession
	p.mu.Unlock()

	answer, err := p.requestGateway(tmuxControlName, tmuxRequest{Action: "capture", Target: target})
	if err != nil {
		p.reply(ctx, b, chatID, fmt.Sprintf("error: %v", err))
		return
	}

	chunks := telegramify.RenderChunks("```"+string(answer.Message)+"```", telegramify.DefaultMaxLength)
	for _, part := range chunks {
		p.replyCode(ctx, b, chatID, part.MarkdownV2)
	}
}

func (p *TelegramChannelPlugin) replyCode(ctx context.Context, b *bot.Bot, chatID int64, text string) {
	_, err := b.SendMessage(ctx, &bot.SendMessageParams{
		ChatID:    chatID,
		Text:      text,
		ParseMode: models.ParseModeMarkdown,
	})
	if err != nil {
		fmt.Printf("telegramchannel: failed to reply to chat %d: %v\n", chatID, err)
	}
}

func (p *TelegramChannelPlugin) replyPick(ctx context.Context, b *bot.Bot, chatID int64) {
	answer, err := p.requestGateway(tmuxControlName, tmuxRequest{Action: "list"})
	if err != nil {
		p.reply(ctx, b, chatID, fmt.Sprintf("error: %v", err))
		return
	}

	panes := make([]paneEntry, 0)
	if err := json.Unmarshal(answer.Message, &panes); err != nil {
		p.reply(ctx, b, chatID, fmt.Sprintf("error: failed to decode session list: %v", err))
		return
	}

	if len(panes) == 0 {
		p.reply(ctx, b, chatID, "no sessions")
		return
	}

	rows := make([][]models.InlineKeyboardButton, 0, len(panes))
	for _, pane := range panes {
		rows = append(rows, []models.InlineKeyboardButton{{
			Text:         fmt.Sprintf("%s · %s", pane.SessionName, pane.Command),
			CallbackData: pickCallbackPrefix + pane.SessionName,
		}})
	}

	_, err = b.SendMessage(ctx, &bot.SendMessageParams{
		ChatID:      chatID,
		Text:        "pick a session:",
		ReplyMarkup: models.InlineKeyboardMarkup{InlineKeyboard: rows},
	})
	if err != nil {
		fmt.Printf("telegramchannel: failed to send keyboard to chat %d: %v\n", chatID, err)
	}
}

func (p *TelegramChannelPlugin) handlePick(ctx context.Context, b *bot.Bot, query *models.CallbackQuery) {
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

func (p *TelegramChannelPlugin) sessionAlive(name string) bool {
	answer, err := p.requestGateway(tmuxControlName, tmuxRequest{Action: "list"})
	if err != nil {
		return false
	}

	panes := make([]paneEntry, 0)
	if err := json.Unmarshal(answer.Message, &panes); err != nil {
		return false
	}

	for _, pane := range panes {
		if pane.SessionName == name {
			return true
		}
	}

	return false
}

func (p *TelegramChannelPlugin) editPickMessage(ctx context.Context, b *bot.Bot, query *models.CallbackQuery, text string) {
	message := query.Message.Message
	if message == nil {
		return
	}

	_, err := b.EditMessageText(ctx, &bot.EditMessageTextParams{
		ChatID:    message.Chat.ID,
		MessageID: message.ID,
		Text:      text,
	})
	if err != nil {
		fmt.Printf("telegramchannel: failed to edit pick message: %v\n", err)
	}
}

func expandHome(path string) string {
	if path != "~" && !strings.HasPrefix(path, "~/") {
		return path
	}

	home, err := os.UserHomeDir()
	if err != nil {
		return path
	}

	return filepath.Join(home, strings.TrimPrefix(path, "~"))
}

func (p *TelegramChannelPlugin) handleCallback(ctx context.Context, b *bot.Bot, query *models.CallbackQuery) {
	if !p.callbackProcessor.CanHandle(query.Data) {
		_, _ = b.AnswerCallbackQuery(ctx, &bot.AnswerCallbackQueryParams{
			CallbackQueryID: query.ID,
			Text:            "error: unknown callback",
		})
		return
	}

	answer, err := p.callbackProcessor.Handle(query.Data)
	if err != nil {
		p.logger.Println(err)
		return
	}

	p.editPickMessage(ctx, b, query, answer)
}
