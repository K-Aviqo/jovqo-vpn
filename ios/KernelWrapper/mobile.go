// Package aviqomobile is a minimal gomobile-bindable wrapper around Aviqo Core
// (Xray fork), created only to attempt an iOS xcframework build on Linux.
package aviqomobile

import (
	"errors"
	"os"
	"strconv"
	"sync"

	"github.com/xtls/xray-core/core"
)

var (
	mu       sync.Mutex
	instance *core.Instance
)

// Version returns the Aviqo Core version string.
func Version() string { return core.Version() }

// Start starts the core with a JSON config. If tunFD >= 0 it is exposed to
// the tun inbound via the XRAY_TUN_FD environment variable (NetworkExtension fd).
func Start(configJSON string, tunFD int64) error {
	mu.Lock()
	defer mu.Unlock()
	if instance != nil {
		return errors.New("aviqo core already running")
	}
	if tunFD >= 0 {
		_ = os.Setenv("XRAY_TUN_FD", strconv.FormatInt(tunFD, 10))
		_ = os.Setenv("xray.tun.fd", strconv.FormatInt(tunFD, 10))
	}
	inst, err := core.StartInstance("json", []byte(configJSON))
	if err != nil {
		return err
	}
	instance = inst
	return nil
}

// Stop stops the running core instance, if any.
func Stop() error {
	mu.Lock()
	defer mu.Unlock()
	if instance == nil {
		return nil
	}
	err := instance.Close()
	instance = nil
	return err
}

// IsRunning reports whether the core instance is running.
func IsRunning() bool {
	mu.Lock()
	defer mu.Unlock()
	return instance != nil && instance.IsRunning()
}
