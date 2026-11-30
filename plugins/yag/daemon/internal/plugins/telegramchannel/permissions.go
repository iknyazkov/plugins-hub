package telegramchannel

import (
	"encoding/json"
	"net/http"

	"github.com/iknyazkov/yag/pkg/gateway"
	"github.com/iknyazkov/yag/pkg/plugin"
)

const (
	permissionDestinationPluginName = "tmux-control"

	SendTmuxAction TmuxAction = "send"
)

type TmuxAction string

type TmuxRequest struct {
	Action TmuxAction `json:"action"`
	Target string     `json:"target"`
	Text   string     `json:"text"`
}

func allowPermission(client *http.Client, address string, session string) error {
	return interactWithPermissionRequest(client, address, session, "1")
}

func denyPermission(client *http.Client, address string, session string) error {
	return interactWithPermissionRequest(client, address, session, "4")
}

func interactWithPermissionRequest(client *http.Client, address string, session string, value string) error {
	tmuxRequest := TmuxRequest{
		Action: SendTmuxAction,
		Target: session,
		Text:   value,
	}
	rawTmuxRequest, err := json.Marshal(tmuxRequest)
	if err != nil {
		return err
	}

	request := gateway.SendParameters{
		Name:    permissionDestinationPluginName,
		Payload: plugin.PayloadMessage{Message: rawTmuxRequest},
	}

	_, err = sendMessageToGateway(client, address, request)
	return err
}
