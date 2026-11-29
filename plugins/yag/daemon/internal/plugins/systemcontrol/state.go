package systemcontrol

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
)

type state struct {
	Version             string `json:"version"`
	TgChatID            int64  `json:"tg_chat_id,omitempty"`
	LastInteractedPanel string `json:"last_interacted_panel,omitempty"`
}

func readState(dir string) state {
	rawBytes, err := os.ReadFile(filepath.Join(dir, stateFileName))
	if err != nil {
		return state{}
	}

	saved := new(state)
	if json.Unmarshal(rawBytes, saved) != nil {
		return state{}
	}

	return *saved
}

func writeState(dir string, saved state) error {
	rawBytes, err := json.Marshal(saved)
	if err != nil {
		return err
	}

	if err := os.WriteFile(filepath.Join(dir, stateFileName), rawBytes, 0o644); err != nil {
		return fmt.Errorf("failed to write %s: %w", stateFileName, err)
	}

	return nil
}

func getConfigDir() string {
	home, err := os.UserHomeDir()
	if err != nil {
		home = os.TempDir()
	}

	return filepath.Join(home, configDirName)
}
