//go:build windows

package watch

import "github.com/kovidgoyal/kitty/tools/config"

func signal_kitty_to_reload_config(kitty_pid int) error {
	return config.SignalKittyToReloadConfig(kitty_pid)
}
