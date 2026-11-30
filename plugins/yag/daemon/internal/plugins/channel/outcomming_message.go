package channel

type Text struct {
	ID                  string `json:"id"`
	IsPermissionRequest bool   `json:"is_permission_request"`
	Content             string `json:"text"`
}
