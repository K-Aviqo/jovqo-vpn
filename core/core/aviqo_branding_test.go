package core_test

import (
	"os"
	"strings"
	"testing"

	"github.com/xtls/xray-core/common/platform"
	"github.com/xtls/xray-core/core"
)

func TestAviqoCoreVersionAttribution(t *testing.T) {
	lines := core.VersionStatement()
	joined := strings.Join(lines, "\n")
	for _, want := range []string{"Aviqo Core", "XTLS/Xray-core", "MPL-2.0", "K总"} {
		if !strings.Contains(joined, want) {
			t.Fatalf("VersionStatement() missing %q; got:\n%s", want, joined)
		}
	}
}

func TestAviqoEnvAliasBackwardCompatibility(t *testing.T) {
	t.Setenv("AVIQO_LOCATION_ASSET", "/tmp/aviqo-assets")
	t.Setenv("XRAY_LOCATION_ASSET", "/tmp/xray-assets")
	got := platform.NewEnvFlag(platform.AssetLocation).GetValue(func() string { return "" })
	if got != "/tmp/aviqo-assets" {
		t.Fatalf("expected AVIQO_LOCATION_ASSET to take precedence, got %q", got)
	}

	_ = os.Unsetenv("AVIQO_LOCATION_ASSET")
	gotFallback := platform.NewEnvFlag(platform.AssetLocation).GetValue(func() string { return "" })
	if gotFallback != "/tmp/xray-assets" {
		t.Fatalf("expected XRAY_LOCATION_ASSET fallback, got %q", gotFallback)
	}
}
