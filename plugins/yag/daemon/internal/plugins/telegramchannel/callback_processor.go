package telegramchannel

import (
	"fmt"
	"strings"

	"github.com/go-telegram/bot/models"
)

const (
	querySeparator = ","
	expectedParts  = 3
)

type Variant struct {
	Label        string
	Domain       string
	Name         string
	Value        string
	CallbackFunc func(variant *Variant) (string, error)
}

type CallbackProcessor struct {
	callbacks map[string]map[string]*Variant
}

func NewCallbackProcessor() *CallbackProcessor {
	return &CallbackProcessor{
		callbacks: make(map[string]map[string]*Variant),
	}
}

func (processor *CallbackProcessor) CanHandle(rawQuery string) bool {
	return processor.callbacks[key(rawQuery)] != nil
}

func (processor *CallbackProcessor) Handle(rawQuery string) (string, error) {
	key := key(rawQuery)
	variants, isExist := processor.callbacks[key]
	if !isExist {
		return "", fmt.Errorf("callback cannot be handled %s", rawQuery)
	}

	callbackVariant, _ := parseRawQuery(rawQuery)
	variant, isExist := variants[callbackVariant.Value]
	if !isExist {
		return "", fmt.Errorf("variant don't exist %s for callback %s", callbackVariant.Value, rawQuery)
	}

	answer, err := variant.CallbackFunc(variant)
	if err != nil {
		return "", err
	}

	delete(variants, callbackVariant.Value)
	processor.callbacks[key] = variants
	return answer, nil
}

func (processor *CallbackProcessor) AddVariants(variants ...*Variant) []models.InlineKeyboardButton {
	buttons := make([]models.InlineKeyboardButton, 0, len(variants))
	for _, variant := range variants {
		key := makeKey(variant.Domain, variant.Name)
		existedVariants, isExist := processor.callbacks[key]
		if !isExist {
			existedVariants = make(map[string]*Variant)
		}

		existedVariants[variant.Value] = variant
		processor.callbacks[key] = existedVariants

		button := models.InlineKeyboardButton{
			Text:         variant.Label,
			CallbackData: rawQuery(variant),
		}
		buttons = append(buttons, button)
	}

	return buttons
}

// Private methods

func key(rawQuery string) string {
	variant, err := parseRawQuery(rawQuery)
	if err != nil {
		return ""
	}

	return makeKey(variant.Domain, variant.Name)
}

func makeKey(domain string, name string) string {
	return domain + querySeparator + name
}

func parseRawQuery(rawQuery string) (*Variant, error) {
	splittedRawQuery := strings.Split(rawQuery, querySeparator)
	if len(splittedRawQuery) != expectedParts {
		return nil, fmt.Errorf("expected callback query parts %d but got %d", expectedParts, len(splittedRawQuery))
	}

	domain := splittedRawQuery[0]
	name := splittedRawQuery[1]
	value := splittedRawQuery[2]

	return &Variant{Domain: domain, Name: name, Value: value}, nil
}

func rawQuery(variant *Variant) string {
	values := []string{variant.Domain, variant.Name, variant.Value}
	return strings.Join(values, querySeparator)
}
