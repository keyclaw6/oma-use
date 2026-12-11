import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "0xkaitou.oma-use"

  visible: bgActive
  implicitWidth: bgActive ? button.implicitWidth : 0
  implicitHeight: bgActive ? button.implicitHeight : 0

  // Testable properties (also inspectable via `omarchy agent look plugin --set ...`)
  property bool bgActive: false
  property int windowCount: 0
  property var sessionsList: []
  property string selectedSession: "default"
  property bool hoverOpen: false
  property bool pinnedOpen: false
  readonly property bool popupOpen: bgActive && (hoverOpen || pinnedOpen)

  property string previewSource: ""
  property int previewSerial: 0
  property bool previewToggle: false
  property string pendingShotPath: ""

  readonly property string homeDir: Quickshell.env("HOME") || ""
  readonly property string stateHome: Quickshell.env("XDG_STATE_HOME") || (homeDir ? homeDir + "/.local/state" : "")
  readonly property string runtimeDir: Quickshell.env("XDG_RUNTIME_DIR") || "/tmp"
  readonly property string statusFilePath: stateHome ? stateHome + "/oma-use/bg/status.json" : ""
  readonly property string omaUseBin: homeDir ? homeDir + "/.local/bin/oma-use" : "oma-use"

  readonly property var currentSessionObj: {
    var list = root.sessionsList || []
    for (var i = 0; i < list.length; i++) {
      if (list[i] && list[i].session === root.selectedSession) return list[i]
    }
    return list.length > 0 ? list[0] : null
  }

  Commons.Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  function close() {
    root.hoverOpen = false
    root.pinnedOpen = false
  }

  function sanitizePlain(val, maxLen) {
    var s = String(val === undefined || val === null ? "" : val)
    s = s.replace(/[\r\n\t]+/g, " ").replace(/[<>]/g, "").trim()
    return s.length > maxLen ? s.slice(0, maxLen - 1) + "…" : s
  }

  function validSessionName(s) {
    return /^[a-zA-Z0-9._-]{1,48}$/.test(String(s || ""))
  }

  function applyStatusText(raw) {
    if (!raw || raw.length > 65536) {
      root.bgActive = false
      root.windowCount = 0
      root.sessionsList = []
      return
    }
    try {
      var data = JSON.parse(raw)
      var rawSessions = Array.isArray(data.sessions) ? data.sessions.slice(0, 8) : []
      var cleanSessions = []
      var total = 0
      for (var i = 0; i < rawSessions.length; i++) {
        var s = rawSessions[i]
        if (!s || !validSessionName(s.session)) continue
        var w = Math.max(0, Math.min(8192, Number(s.width) || 1920))
        var h = Math.max(0, Math.min(8192, Number(s.height) || 1080))
        var wc = Math.max(0, Math.min(200, Number(s.windows) || 0))
        var rawTitles = Array.isArray(s.titles) ? s.titles.slice(0, 4) : []
        var titles = []
        for (var j = 0; j < rawTitles.length; j++) {
          var t = sanitizePlain(rawTitles[j], 58)
          if (t.length > 0) titles.push(t)
        }
        total += wc
        cleanSessions.push({
          session: String(s.session),
          width: w,
          height: h,
          windows: wc,
          renderer: sanitizePlain(s.renderer || "gles2", 16),
          titles: titles
        })
      }
      root.sessionsList = cleanSessions
      root.bgActive = Boolean(data.active) && cleanSessions.length > 0
      root.windowCount = total
      if (cleanSessions.length > 0) {
        var found = false
        for (var k = 0; k < cleanSessions.length; k++) {
          if (cleanSessions[k].session === root.selectedSession) { found = true; break }
        }
        if (!found) root.selectedSession = cleanSessions[0].session
      } else {
        root.close()
        root.previewSource = ""
      }
    } catch (e) {
      root.bgActive = false
      root.windowCount = 0
      root.sessionsList = []
    }
  }

  // Zero-polling FileView watcher: idle = 0 timers, 0 spawned processes
  FileView {
    id: statusWatcher
    path: root.statusFilePath
    watchChanges: true
    blockLoading: true
    printErrors: false
    onLoaded: root.applyStatusText(text())
    onFileChanged: {
      reload()
      root.applyStatusText(text())
    }
  }

  Component.onCompleted: {
    if (statusWatcher.loaded) root.applyStatusText(statusWatcher.text())
  }

  // Smooth hover-intent open & grace close so cursor can glide from bar icon into PopupCard
  readonly property bool pointerOver: button.tooltipHovered || popup.containsMouse

  onPointerOverChanged: {
    if (!root.bgActive || root.pinnedOpen) return
    if (pointerOver) {
      hoverCloseTimer.stop()
      if (!root.hoverOpen) hoverOpenTimer.restart()
    } else {
      hoverOpenTimer.stop()
      if (root.hoverOpen) hoverCloseTimer.restart()
    }
  }

  Timer {
    id: hoverOpenTimer
    interval: 110
    repeat: false
    onTriggered: {
      if (root.bgActive && root.pointerOver) root.hoverOpen = true
    }
  }

  Timer {
    id: hoverCloseTimer
    interval: 240
    repeat: false
    onTriggered: {
      if (!root.pointerOver && !root.pinnedOpen) root.hoverOpen = false
    }
  }

  // Live preview refresher: runs ONLY while the hover/click popup is open
  function capturePreview() {
    if (!root.popupOpen || !root.bgActive || shotProc.running) return
    var sess = root.currentSessionObj ? root.currentSessionObj.session : "default"
    if (!validSessionName(sess)) return
    root.previewToggle = !root.previewToggle
    var outPath = root.runtimeDir + "/oma-use-bar-preview-" + (root.previewToggle ? "a" : "b") + ".png"
    root.pendingShotPath = outPath
    shotProc.command = [root.omaUseBin, "bg", "--session", sess, "shot", "--scale", "540", "--out", outPath]
    shotProc.running = true
  }

  Timer {
    id: previewTimer
    interval: 550
    repeat: true
    running: root.popupOpen && root.bgActive
    triggeredOnStart: true
    onTriggered: root.capturePreview()
  }

  Process {
    id: shotProc
    onExited: function(exitCode) {
      if (exitCode === 0 && root.pendingShotPath.length > 0) {
        root.previewSerial += 1
        root.previewSource = "file://" + root.pendingShotPath + "?v=" + root.previewSerial
      }
    }
  }

  Process {
    id: actionProc
  }

  function runBgAction(subcmd) {
    var sess = root.currentSessionObj ? root.currentSessionObj.session : "default"
    if (!validSessionName(sess) || actionProc.running) return
    if (subcmd === "peek") {
      actionProc.command = [root.omaUseBin, "bg", "--session", sess, "peek", "start", "--size", "520x380", "--collaborate"]
      root.close()
    } else if (subcmd === "clean") {
      actionProc.command = [root.omaUseBin, "bg", "--session", sess, "clean"]
    } else if (subcmd === "stop") {
      actionProc.command = [root.omaUseBin, "bg", "--session", sess, "stop"]
      root.close()
    } else {
      return
    }
    actionProc.running = true
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    visible: root.bgActive
    keepSpace: false
    active: root.bgActive
    useActiveColor: false
    text: root.bgActive
      ? (root.windowCount > 0 ? "󱄄 " + Commons.I18n.formatNumber(root.windowCount) : "󱄄")
      : ""
    tooltipText: root.popupOpen ? "" : root.sanitizePlain(strings.t("tooltip"), 96)
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) {
        root.runBgAction("peek")
      } else {
        root.pinnedOpen = !root.pinnedOpen
        if (!root.pinnedOpen) root.hoverOpen = false
      }
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    triggerMode: root.pinnedOpen ? "click" : "hover"
    contentWidth: popup.fittedContentWidth(Style.space(360))
    contentHeight: popup.fittedContentHeight(cardCol.implicitHeight)

    Column {
      id: cardCol
      width: parent.width
      spacing: Style.space(8)

      // Header row
      Row {
        width: parent.width
        spacing: Style.space(8)

        Text {
          textFormat: Text.PlainText
          text: "󱄄  " + strings.t("title")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.subtitle
          font.bold: true
          anchors.verticalCenter: parent.verticalCenter
        }

        Rectangle {
          radius: Style.space(6)
          color: Qt.alpha(Commons.Color.accent, 0.18)
          border.color: Qt.alpha(Commons.Color.accent, 0.65)
          border.width: 1
          width: liveLbl.implicitWidth + Style.space(12)
          height: liveLbl.implicitHeight + Style.space(4)
          anchors.verticalCenter: parent.verticalCenter

          Text {
            id: liveLbl
            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: strings.t("live")
            color: Commons.Color.accent
            font.family: Style.font.family
            font.pixelSize: Style.font.caption
            font.bold: true
          }
        }
      }

      // Meta subtitle (resolution + window count + renderer)
      Text {
        width: parent.width
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: Commons.Color.popups.text
        opacity: 0.72
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        text: {
          var s = root.currentSessionObj
          if (!s) return strings.tn("windows", root.windowCount).arg(Commons.I18n.formatNumber(root.windowCount))
          return s.session + " · " + s.width + "×" + s.height + " · " +
            strings.tn("windows", s.windows).arg(Commons.I18n.formatNumber(s.windows))
        }
      }

      // Session switcher pills (only shown when >1 parallel session is running)
      Flow {
        width: parent.width
        spacing: Style.space(6)
        visible: (root.sessionsList || []).length > 1

        Repeater {
          model: root.sessionsList
          delegate: Rectangle {
            required property var modelData
            readonly property bool selected: modelData.session === root.selectedSession
            radius: Style.space(6)
            color: selected ? Qt.alpha(Commons.Color.accent, 0.22) : Qt.rgba(1, 1, 1, 0.06)
            border.color: selected ? Commons.Color.accent : Commons.Color.popups.border
            border.width: 1
            width: sessTxt.implicitWidth + Style.space(14)
            height: sessTxt.implicitHeight + Style.space(6)

            Text {
              id: sessTxt
              anchors.centerIn: parent
              textFormat: Text.PlainText
              text: modelData.session
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.caption
              font.bold: selected
            }

            MouseArea {
              anchors.fill: parent
              cursorShape: Qt.PointingHandCursor
              onClicked: {
                root.selectedSession = modelData.session
                root.capturePreview()
              }
            }
          }
        }
      }

      // Live refreshing preview frame
      Rectangle {
        width: parent.width
        height: Math.round(width * 0.60)
        radius: Style.space(8)
        clip: true
        color: Qt.rgba(0.04, 0.06, 0.10, 0.92)
        border.color: Commons.Color.popups.border
        border.width: 1

        Image {
          anchors.fill: parent
          anchors.margins: 1
          source: root.previewSource
          cache: false
          asynchronous: true
          smooth: true
          fillMode: Image.PreserveAspectFit
          visible: root.previewSource !== ""
        }

        Text {
          anchors.centerIn: parent
          visible: root.previewSource === ""
          textFormat: Text.PlainText
          text: strings.t("previewLoading")
          color: Commons.Color.popups.text
          opacity: 0.6
          font.family: Style.font.family
          font.pixelSize: Style.font.caption
        }
      }

      // Open window titles (capped, plain text)
      Column {
        width: parent.width
        spacing: Style.space(2)
        visible: root.currentSessionObj && root.currentSessionObj.titles && root.currentSessionObj.titles.length > 0

        Repeater {
          model: (root.currentSessionObj && root.currentSessionObj.titles) ? root.currentSessionObj.titles.slice(0, 3) : []
          delegate: Text {
            required property string modelData
            width: parent.width
            textFormat: Text.PlainText
            elide: Text.ElideRight
            text: "· " + modelData
            color: Commons.Color.popups.text
            opacity: 0.78
            font.family: Style.font.family
            font.pixelSize: Style.font.caption
          }
        }
      }

      // Action buttons: Pop Out / Clean / Stop
      Row {
        width: parent.width
        spacing: Style.space(6)

        Repeater {
          model: [
            { id: "peek", label: strings.t("popOut"), accent: true },
            { id: "clean", label: strings.t("clean"), accent: false },
            { id: "stop", label: strings.t("stop"), accent: false }
          ]
          delegate: Rectangle {
            required property var modelData
            width: Math.floor((cardCol.width - Style.space(12)) / 3)
            height: Style.space(28)
            radius: Style.space(6)
            color: btnArea.containsMouse
              ? (modelData.accent ? Qt.alpha(Commons.Color.accent, 0.30) : Qt.rgba(1, 1, 1, 0.14))
              : (modelData.accent ? Qt.alpha(Commons.Color.accent, 0.16) : Qt.rgba(1, 1, 1, 0.07))
            border.color: modelData.accent ? Qt.alpha(Commons.Color.accent, 0.65) : Commons.Color.popups.border
            border.width: 1

            Behavior on color { ColorAnimation { duration: Style.duration(140); easing.type: Easing.OutCubic } }

            Text {
              anchors.centerIn: parent
              textFormat: Text.PlainText
              text: modelData.label
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.caption
              font.bold: modelData.accent
            }

            MouseArea {
              id: btnArea
              anchors.fill: parent
              hoverEnabled: true
              cursorShape: Qt.PointingHandCursor
              onClicked: root.runBgAction(modelData.id)
            }
          }
        }
      }
    }
  }
}
