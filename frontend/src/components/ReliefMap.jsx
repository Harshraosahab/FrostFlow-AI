import "leaflet/dist/leaflet.css";
import { useEffect, useMemo } from "react";
import {
  CircleMarker,
  MapContainer,
  Popup,
  TileLayer,
  Tooltip,
  useMap,
} from "react-leaflet";
import { formatCategory, formatPriority } from "../data/constants";
import styles from "./ReliefMap.module.css";

const PRIORITY_COLORS = {
  critical: "#dc2626",
  high: "#d97706",
  medium: "#0284c7",
  low: "#16a34a",
};

const DEFAULT_CENTER = [28.6139, 77.209];
const DEFAULT_ZOOM = 5;

function MapViewportController({ markers, selectedLocationKey }) {
  const map = useMap();

  useEffect(() => {
    if (!markers || markers.length === 0) {
      map.setView(DEFAULT_CENTER, DEFAULT_ZOOM, { animate: false });
      return;
    }

    if (selectedLocationKey) {
      const target = markers.find((m) => m.location_key === selectedLocationKey);
      if (target) {
        map.setView(
          [target.latitude, target.longitude],
          Math.max(map.getZoom(), 9),
          { animate: false }
        );
        return;
      }
    }

    if (markers.length === 1) {
      map.setView([markers[0].latitude, markers[0].longitude], 9, {
        animate: false,
      });
      return;
    }

    const bounds = markers.map((m) => [m.latitude, m.longitude]);
    map.fitBounds(bounds, { padding: [36, 36], maxZoom: 11, animate: false });
  }, [map, markers, selectedLocationKey]);

  return null;
}

export function ReliefMap({ markers, selectedLocationKey, onSelectMarker }) {
  const validMarkers = useMemo(
    () =>
      (markers || []).filter(
        (m) =>
          typeof m.latitude === "number" &&
          typeof m.longitude === "number" &&
          Number.isFinite(m.latitude) &&
          Number.isFinite(m.longitude)
      ),
    [markers]
  );

  return (
    <div className={styles.mapShell}>
      <div className={styles.mapCanvasWrap}>
        <MapContainer
          center={DEFAULT_CENTER}
          zoom={DEFAULT_ZOOM}
          className={styles.mapContainer}
          scrollWheelZoom
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          <MapViewportController
            markers={validMarkers}
            selectedLocationKey={selectedLocationKey}
          />

          {validMarkers.map((marker) => {
            const color =
              PRIORITY_COLORS[marker.dominant_priority] || PRIORITY_COLORS.medium;
            const isSelected = marker.location_key === selectedLocationKey;
            const radius = Math.min(18, 7 + Math.sqrt(marker.request_count) * 2.5);

            return (
              <span key={marker.location_key}>
                {marker.is_hotspot ? (
                  <CircleMarker
                    center={[marker.latitude, marker.longitude]}
                    radius={radius + 7}
                    pathOptions={{
                      color: "#b91c1c",
                      weight: 1.5,
                      dashArray: "4 3",
                      fillColor: "#fecaca",
                      fillOpacity: 0.25,
                    }}
                    interactive={false}
                  />
                ) : null}

                <CircleMarker
                  center={[marker.latitude, marker.longitude]}
                  radius={radius}
                  pathOptions={{
                    color: isSelected ? "#0f172a" : "#ffffff",
                    weight: isSelected ? 2.5 : 1.75,
                    fillColor: color,
                    fillOpacity: 0.88,
                  }}
                  eventHandlers={{
                    click: () => onSelectMarker?.(marker.location_key),
                  }}
                >
                  <Tooltip direction="top" offset={[0, -6]}>
                    <div className={styles.tooltipBody}>
                      <strong>{marker.display_name}</strong>
                      <span>
                        {marker.request_count} request
                        {marker.request_count === 1 ? "" : "s"} ·{" "}
                        {marker.total_demand.toLocaleString()} units
                      </span>
                    </div>
                  </Tooltip>
                  <Popup>
                    <div className={styles.popupBody}>
                      <div className={styles.popupTitle}>{marker.display_name}</div>
                      <div className={styles.popupMeta}>
                        <span>
                          Priority: {formatPriority(marker.dominant_priority)}
                        </span>
                        <span>
                          Hotspot Score: {marker.hotspot_score.toFixed(1)}/100
                        </span>
                        <span>
                          Requests: {marker.request_count} ({marker.total_demand.toLocaleString()} units)
                        </span>
                        <span>
                          Coordinates:{" "}
                          {marker.location_verified ? "Verified" : "Unverified"} (
                          {marker.location_precision})
                        </span>
                        {marker.main_categories?.[0] ? (
                          <span>
                            Top Supply:{" "}
                            {formatCategory(marker.main_categories[0].category)}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </Popup>
                </CircleMarker>
              </span>
            );
          })}
        </MapContainer>

        {validMarkers.length === 0 ? (
          <div className={styles.noMarkersOverlay} role="status">
            <strong>No located relief requests match current filters</strong>
            <span>
              Requests without coordinates are excluded from the map and listed in
              the Unlocated Requests panel below.
            </span>
          </div>
        ) : null}
      </div>

      <div className={styles.legend} aria-label="Map legend">
        <div className={styles.legendItems}>
          <span className={styles.legendItem}>
            <span
              className={styles.legendDot}
              style={{ backgroundColor: PRIORITY_COLORS.critical }}
            />
            Critical
          </span>
          <span className={styles.legendItem}>
            <span
              className={styles.legendDot}
              style={{ backgroundColor: PRIORITY_COLORS.high }}
            />
            High
          </span>
          <span className={styles.legendItem}>
            <span
              className={styles.legendDot}
              style={{ backgroundColor: PRIORITY_COLORS.medium }}
            />
            Medium
          </span>
          <span className={styles.legendItem}>
            <span
              className={styles.legendDot}
              style={{ backgroundColor: PRIORITY_COLORS.low }}
            />
            Low
          </span>
          <span className={styles.legendItem}>
            <span className={styles.hotspotRingSwatch} />
            Demand Hotspot (min 2 requests)
          </span>
        </div>
        <span className={styles.legendNote}>
          Markers render strictly from stored finite coordinates.
        </span>
      </div>
    </div>
  );
}
