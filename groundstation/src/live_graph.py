import sys
import os
import time

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "tests"))

from PyQt5 import QtWidgets, QtCore, QtGui
from PyQt5.QtWebEngineWidgets import QWebEngineView
import pyqtgraph as pg
from fake_packet_source import FakePacketSource


LEAFLET_HTML = """
<!DOCTYPE html>
<html>
<head>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <style> #map { height: 100vh; width: 100vw; margin: 0; } body { margin: 0; } </style>
</head>
<body>
<div id="map"></div>
<script>
    var map = L.map('map').setView([-38.6857, 176.0702], 15);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors'
    }).addTo(map);
    var marker = L.marker([-38.6857, 176.0702]).addTo(map);
    var path = L.polyline([[-38.6857, 176.0702]], {color: 'red'}).addTo(map);

    function updateMarker(lat, lon) {
        var pos = [lat, lon];
        marker.setLatLng(pos);
        path.addLatLng(pos);
        map.panTo(pos);
    }
</script>
</body>
</html>
"""


class StatBox(QtWidgets.QFrame):
    """A single labeled stat box, e.g. Packet Count or State."""

    def __init__(self, label_text):
        super().__init__()
        self.setStyleSheet(
            "background-color: #1e1e1e; border: 1px solid #444; border-radius: 6px;"
        )
        layout = QtWidgets.QVBoxLayout(self)

        self.title_label = QtWidgets.QLabel(label_text)
        self.title_label.setStyleSheet("color: #888; font-size: 13pt; border: none;")
        self.title_label.setAlignment(QtCore.Qt.AlignCenter)

        self.value_label = QtWidgets.QLabel("--")
        self.value_label.setStyleSheet(
            "color: #eee; font-size: 22pt; font-weight: bold; border: none;"
        )
        self.value_label.setAlignment(QtCore.Qt.AlignCenter)

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)

    def set_value(self, text):
        self.value_label.setText(str(text))


class LiveGraphWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CanSat Ground Station")

        self.source = FakePacketSource()

        self.times = []
        self.altitudes = []
        self.airspeeds = []

        central = QtWidgets.QWidget()
        outer_layout = QtWidgets.QVBoxLayout(central)
        self.setCentralWidget(central)

        # ---------- top row: stat boxes ----------
        stats_row = QtWidgets.QHBoxLayout()
        outer_layout.addLayout(stats_row, stretch=0)

        self.team_box = StatBox("TEAM ID")
        self.packet_box = StatBox("PACKET COUNT")
        self.mission_time_box = StatBox("MISSION TIME (UTC)")
        self.elapsed_box = StatBox("TIME SINCE LAUNCH")
        self.state_box = StatBox("STATE")

        for box in [self.team_box, self.packet_box, self.mission_time_box,
                    self.elapsed_box, self.state_box]:
            stats_row.addWidget(box)

        # ---------- middle row: graphs | map | video ----------
        content_row = QtWidgets.QHBoxLayout()
        outer_layout.addLayout(content_row, stretch=3)

        # graphs panel
        graphs_panel = QtWidgets.QVBoxLayout()
        content_row.addLayout(graphs_panel, stretch=3)

        altitude_row = QtWidgets.QHBoxLayout()
        graphs_panel.addLayout(altitude_row)
        self.altitude_plot_full = self._make_plot("Altitude - Full Mission", "m")
        self.altitude_curve_full = self.altitude_plot_full.plot(pen=pg.mkPen("g", width=2))
        altitude_row.addWidget(self.altitude_plot_full)
        self.altitude_plot_recent = self._make_plot("Altitude - Last 10s", "m")
        self.altitude_curve_recent = self.altitude_plot_recent.plot(pen=pg.mkPen("g", width=2))
        altitude_row.addWidget(self.altitude_plot_recent)

        airspeed_row = QtWidgets.QHBoxLayout()
        graphs_panel.addLayout(airspeed_row)
        self.airspeed_plot_full = self._make_plot("Airspeed - Full Mission", "m/s")
        self.airspeed_curve_full = self.airspeed_plot_full.plot(pen=pg.mkPen("c", width=2))
        airspeed_row.addWidget(self.airspeed_plot_full)
        self.airspeed_plot_recent = self._make_plot("Airspeed - Last 10s", "m/s")
        self.airspeed_curve_recent = self.airspeed_plot_recent.plot(pen=pg.mkPen("c", width=2))
        airspeed_row.addWidget(self.airspeed_plot_recent)

        # GPS ground track panel (offline, plain X-Y plot instead of map tiles)
        self.gps_plot = pg.PlotWidget(title="GPS Ground Track")
        self.gps_plot.setLabel("left", "Latitude", units="deg")
        self.gps_plot.setLabel("bottom", "Longitude", units="deg")
        self.gps_plot.getPlotItem().titleLabel.item.setFont(QtGui.QFont("Arial", 13))
        self.gps_plot.getAxis("left").setStyle(tickFont=QtGui.QFont("Arial", 9))
        self.gps_plot.getAxis("bottom").setStyle(tickFont=QtGui.QFont("Arial", 9))
        self.gps_plot.setAspectLocked(True)

        self.gps_path_curve = self.gps_plot.plot(pen=pg.mkPen("y", width=2))
        self.gps_current_point = self.gps_plot.plot(
            pen=None, symbol="o", symbolBrush="r", symbolSize=14
        )

        content_row.addWidget(self.gps_plot, stretch=2)

        self.gps_lats = []
        self.gps_lons = []

        # video placeholder panel
        self.video_placeholder = QtWidgets.QLabel("VIDEO FEED\n(coming soon)")
        self.video_placeholder.setAlignment(QtCore.Qt.AlignCenter)
        self.video_placeholder.setStyleSheet(
            "background-color: #111; color: #666; font-size: 28px; font-weight: bold; "
            "border: 2px dashed #444;"
        )
        self.video_placeholder.setMinimumWidth(400)
        content_row.addWidget(self.video_placeholder, stretch=2)

        # ---------- bottom row: debug log ----------
        debug_label = QtWidgets.QLabel("DEBUG LOG")
        debug_label.setStyleSheet("color: #888; font-size: 12pt; padding-top: 6px;")
        outer_layout.addWidget(debug_label, stretch=0)

        self.debug_log = QtWidgets.QPlainTextEdit()
        self.debug_log.setReadOnly(True)
        self.debug_log.setMaximumBlockCount(200)
        self.debug_log.setStyleSheet(
            "background-color: #0d0d0d; color: #6f6; font-family: Consolas, monospace; "
            "font-size: 10pt;"
        )
        self.debug_log.setFixedHeight(140)
        outer_layout.addWidget(self.debug_log, stretch=0)

        # ---------- timer ----------
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.update_data)
        self.timer.start(int(1000 / 8))

    def _make_plot(self, title, unit):
        plot = pg.PlotWidget(title=title)
        plot.setLabel("left", title.split(" - ")[0], units=unit)
        plot.setLabel("bottom", "Time", units="s")
        plot.getPlotItem().titleLabel.item.setFont(QtGui.QFont("Arial", 13))
        plot.getAxis("left").setStyle(tickFont=QtGui.QFont("Arial", 9))
        plot.getAxis("bottom").setStyle(tickFont=QtGui.QFont("Arial", 9))
        return plot

    def update_data(self):
        packet = self.source.next_packet()
        now = time.time() - self.source.t0

        self.times.append(now)
        self.altitudes.append(packet["altitude"])
        self.airspeeds.append(packet["airspeed"])

        self.altitude_curve_full.setData(self.times, self.altitudes)
        self.airspeed_curve_full.setData(self.times, self.airspeeds)

        cutoff = now - 10
        recent_times = [t for t in self.times if t >= cutoff]
        recent_alt = self.altitudes[-len(recent_times):]
        recent_air = self.airspeeds[-len(recent_times):]
        self.altitude_curve_recent.setData(recent_times, recent_alt)
        self.airspeed_curve_recent.setData(recent_times, recent_air)

        # update stat boxes
        self.team_box.set_value(packet["team_id"])
        self.packet_box.set_value(packet["packet_count"])
        self.mission_time_box.set_value(packet["mission_time"])
        self.elapsed_box.set_value(f"{now:.1f} s")
        self.state_box.set_value(packet["state"])

        # update GPS ground track
        self.gps_lats.append(packet["gps_latitude"])
        self.gps_lons.append(packet["gps_longitude"])
        self.gps_path_curve.setData(self.gps_lons, self.gps_lats)
        self.gps_current_point.setData([packet["gps_longitude"]], [packet["gps_latitude"]])

        # append to debug log
        self.debug_log.appendPlainText(
            f"[{packet['mission_time']}] pkt={packet['packet_count']} "
            f"state={packet['state']} alt={packet['altitude']}m "
            f"air={packet['airspeed']}m/s "
            f"gps=({packet['gps_latitude']},{packet['gps_longitude']}) "
            f"sats={packet['gps_sats']}"
        )


def main():
    app = QtWidgets.QApplication(sys.argv)
    window = LiveGraphWindow()
    window.showMaximized()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()