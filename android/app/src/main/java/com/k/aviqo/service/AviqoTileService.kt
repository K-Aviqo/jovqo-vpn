// AviqoTileService.kt
// Aviqo v4.1 for Android · 状态栏下拉快捷磁贴开关
package com.k.aviqo.service

import android.content.Intent
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService

class AviqoTileService : TileService() {
    override fun onClick() {
        super.onClick()
        val tile = qsTile ?: return
        val turningOn = tile.state != Tile.STATE_ACTIVE
        tile.state = if (turningOn) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        tile.label = if (turningOn) "Aviqo 已连接" else "Aviqo"
        tile.updateTile()

        val intent = Intent(this, AviqoVpnService::class.java).apply {
            action = if (turningOn) AviqoVpnService.ACTION_START else AviqoVpnService.ACTION_STOP
        }
        if (turningOn) startForegroundService(intent) else startService(intent)
    }
}
