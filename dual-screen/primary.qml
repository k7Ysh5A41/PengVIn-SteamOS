// SPDX-License-Identifier: MIT
import QtQuick
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore

// Temporary diagnostic applet. No window, input handling, desktop files or new view.
PlasmoidItem {
    id: probe
    width: 1
    height: 1
    opacity: 0
    enabled: false
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    preferredRepresentation: fullRepresentation
    fullRepresentation: Component { Item {} }
    property int tick: 0
    property int flags: 0
    property string first: ""
    property int settled: 0

    function hostItem() {
        let p = probe.parent
        for (let n = 0; p && n < 36; ++n, p = p.parent) {
            if (p.objectName === "folder" && p.isFolder && p.isContainment &&
                    p.plasmoid && p.plasmoid === Plasmoid.containment) return p
        }
        return null
    }

    // Count non-placeholder delegates that intersect the visible viewport.
    function stats(layer) {
        let ready = layer && layer.ready && layer.view && layer.model
        let m = ready ? layer.model : null
        let grid = ready ? layer.view.view : null
        let shown = 0
        if (grid && grid.visible && grid.width > 0 && grid.height > 0) {
            for (let i = 0; i < Math.min(4096, grid.count); ++i) {
                let obj = grid.itemAtIndex(i)
                if (!obj || obj.blank || !obj.visible || obj.opacity <= 0 ||
                        obj.width <= 0 || obj.height <= 0) continue
                if (obj.iconArea !== undefined && (!obj.iconArea || !obj.iconArea.visible)) continue
                let xy = obj.mapToItem(grid, 0, 0)
                if (xy.x < grid.width && xy.y < grid.height &&
                        xy.x + obj.width > 0 && xy.y + obj.height > 0) ++shown
            }
        }
        return [m ? 1 : 0, m ? m.rowCount() : 0, grid ? grid.count : 0, shown]
    }

    function done(status, values) {
        cycle.stop()
        let report = status + "," + flags + "," + (first || "0,0,0,0") + "," + values.join(",")
        Plasmoid.configuration.report = report
        console.info("PVLG66VIEW " + Plasmoid.containment.id + " " + report)
    }

    function examine() {
        ++tick
        let host = hostItem()
        let empty = [0, 0, 0, 0]
        if (!host || !host.fullRepresentationItem) {
            if (tick >= 10) done("unavailable", empty)
            return
        }
        if (String(host.plasmoid.configuration.url) !== "desktop:/" ||
                Number(host.plasmoid.configuration.filterMode) !== 0) {
            done("different", empty)
            return
        }
        let layer = host.folderViewLayer
        if (!layer) {
            if (tick >= 10) done("unavailable", empty)
            return
        }
        let now = stats(layer)
        if (!first) first = now.join(",")
        if (now[3] > 0) {
            if (++settled >= 2 || tick >= 18) done("visible", now)
            return
        }
        settled = 0
        if (tick >= 18) {
            done("empty", now)
            return
        }
        if (tick < 3 || layer.status === Loader.Loading) return
        if (!layer.ready) {
            if (!(flags & 1)) {
                flags |= 1
                layer.active = true
            }
            return
        }
        let m = layer.model
        let v = layer.view
        if (!m || !v || m.dragging || m.creatingNewItems ||
                String(m.url) !== "desktop:/" || (m.status === 2 && tick !== 6)) return
        if (tick === 3) {
            flags |= 2
            m.refresh()
        } else if (tick === 6) {
            // Recreate only FolderViewLayer. The applets, panels and wallpaper stay alive.
            flags |= 4
            layer.active = false
            layer.active = true
        } else if (tick === 10 && now[1] === 0 && m.usedByContainment) {
            // Bypass per-screen filtering on this model for this session only.
            // The second desktop and global sharedDesktops stay unchanged.
            flags |= 8
            m.usedByContainment = false
            // setUsedByContainment doesn't invalidate QSortFilterProxyModel.
            // A directory refresh alone need not signal already-listed items.
            if (typeof m.invalidate === "function") m.invalidate()
            else {
                let oldMode = m.filterMode
                if (oldMode === 0) {
                    m.filterMode = 1
                    m.filterMode = oldMode
                }
            }
            m.refresh()
        } else if (tick === 13 && now[1] > 0 && v.view) {
            flags |= 16
            v.view.positionViewAtBeginning()
            if (v.sortMode === -1) v.sortMode = 0
            m.refresh()
        }
    }
    Timer {
        id: cycle
        interval: 500
        running: true
        repeat: true
        onTriggered: {
            try { probe.examine() }
            catch (err) { probe.done("unsupported", [0, 0, 0, 0]) }
        }
    }
}
