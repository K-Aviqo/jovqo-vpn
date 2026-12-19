// Package core provides an entry point to use Xray core functionalities.
//
// Xray makes it possible to accept incoming network connections with certain
// protocol, process the data, and send them through another connection with
// the same or a difference protocol on demand.
//
// It may be configured to work with multiple protocols at the same time, and
// uses the internal router to tunnel through different inbound and outbound
// connections.
package core

import (
	"runtime"
	"runtime/debug"

	"github.com/xtls/xray-core/common/serial"
	"github.com/xtls/xray-core/common/version"
)

const (
	Version_x = version.Major
	Version_y = version.Minor
	Version_z = version.Patch
)

var (
	build    = "Aviqo-4.0"
	codename = "Aviqo Core, based on XTLS/Xray-core (MPL-2.0)"
	intro    = "Aviqo Core by K总 · Derived from XTLS/Xray-core under Mozilla Public License 2.0."
)

func init() {
	// Manually injected
	if build != "Custom" && build != "Aviqo-4.0" {
		return
	}
	info, ok := debug.ReadBuildInfo()
	if !ok {
		return
	}
	var isDirty bool
	var foundBuild bool
	for _, setting := range info.Settings {
		switch setting.Key {
		case "vcs.revision":
			if len(setting.Value) < 7 {
				return
			}
			build = "Aviqo-" + setting.Value[:7]
			foundBuild = true
		case "vcs.modified":
			isDirty = setting.Value == "true"
		}
	}
	if isDirty && foundBuild {
		build += "-dirty"
	}
}

// Version returns Aviqo Core's upstream Xray base version as a string, in the form of "x.y.z".
func Version() string {
	return version.String()
}

// VersionStatement returns a list of strings representing the full version and license attribution info.
func VersionStatement() []string {
	return []string{
		serial.Concat("Aviqo Core ", Version(), " (", codename, ") ", build, " (", runtime.Version(), " ", runtime.GOOS, "/", runtime.GOARCH, ")"),
		intro,
	}
}
