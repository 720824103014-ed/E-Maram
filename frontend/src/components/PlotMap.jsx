import { useEffect, useState } from "react";
import { MapContainer, Marker, TileLayer, useMap, useMapEvents } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useTranslation } from "react-i18next";

// Default Kanniyakumari district centre (Nagercoil)
const DEFAULT_CENTER = [8.1783, 77.4344];

const pinIcon = L.divIcon({
  className: "emaram-map-pin",
  html: '<div style="width:22px;height:22px;border-radius:50%;background:#1b5e20;border:3px solid #ffffff;box-shadow:0 2px 6px rgba(0,0,0,0.4);"></div>',
  iconSize: [22, 22],
  iconAnchor: [11, 11]
});

function MapClickHandler({ onSelect }) {
  useMapEvents({
    click(event) {
      onSelect(
        Number(event.latlng.lat.toFixed(6)),
        Number(event.latlng.lng.toFixed(6))
      );
    }
  });
  return null;
}

function RecenterMap({ point }) {
  const map = useMap();
  useEffect(() => {
    if (point) {
      map.setView(point, map.getZoom());
    }
  }, [point, map]);
  return null;
}

export default function PlotMap({ lat, lng, onChange }) {
  const { t } = useTranslation();
  const [tileError, setTileError] = useState(false);

  const hasPoint =
    lat !== null &&
    lat !== undefined &&
    lat !== "" &&
    lng !== null &&
    lng !== undefined &&
    lng !== "" &&
    !Number.isNaN(Number(lat)) &&
    !Number.isNaN(Number(lng));

  const point = hasPoint ? [Number(lat), Number(lng)] : null;
  const center = point || DEFAULT_CENTER;
  const tileUrl =
    import.meta.env.VITE_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

  return (
    <div className="map-wrapper">
      {tileError && <p className="warning-box">{t("apply.tileOfflineWarning")}</p>}
      <MapContainer
        center={center}
        zoom={13}
        style={{ height: 240, width: "100%", borderRadius: "8px", background: "#e8efe8" }}
      >
        <TileLayer
          url={tileUrl}
          attribution="&copy; OpenStreetMap contributors"
          eventHandlers={{
            tileerror: () => setTileError(true)
          }}
        />
        <MapClickHandler onSelect={onChange} />
        <RecenterMap point={point} />
        {point && <Marker position={point} icon={pinIcon} />}
      </MapContainer>
    </div>
  );
}
