package telegramchannel

import (
	"encoding/json"

	"github.com/iknyazkov/yag/pkg/plugin"
)

const (
	StateRequest            Request = "state"
	SaveChatIDRequest       Request = "save_chat_id"
	SaveLastInteractedPanel Request = "save_last_interacted_panel"
	ConfigRequest           Request = "config"
	VersionRequest          Request = "version"
	RebootRequest           Request = "reboot"
)

type Request string

type RequestInput struct {
	Request             Request `json:"request"`
	ChatID              int64   `json:"chat_id,omitempty"`
	LastInteractedPanel string  `json:"last_interacted_panel,omitempty"`
}

func (input RequestInput) PayloadMessage() plugin.PayloadMessage {
	rawBytes, _ := json.Marshal(input)
	return plugin.PayloadMessage{Message: rawBytes}
}
