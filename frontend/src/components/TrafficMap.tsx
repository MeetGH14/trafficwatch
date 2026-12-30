import { useEffect, useRef, useState } from "react";
import { Map, NavigationControl, setWorkerUrl, type MapLayerMouseEvent } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";
import type { Report } from "../services/api";

setWorkerUrl(workerUrl);

type Props = { reports: Report[]; loading: boolean; error: boolean; selectingLocation: boolean; userLocation: { latitude: number; longitude: number } | null; onSelectReport: (report: Report) => void; onPickLocation: (latitude: number, longitude: number) => void; mapRef: React.MutableRefObject<Map | null> };
const categoryColor = ["match", ["get", "category"], "accident", "#c75e49", "congestion", "#d08b39", "closure", "#7466a4", "signal", "#397aa5", "hazard", "#bd8c30", "wrong_way", "#c75e49", "dangerous_driving", "#ba5048", "enforcement_awareness", "#5266a8", "#36764c"] as const;

export default function TrafficMap({ reports, loading, error, selectingLocation, userLocation, onSelectReport, onPickLocation, mapRef }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const current = useRef({ reports, selectingLocation, onSelectReport, onPickLocation });
  useEffect(() => { current.current = { reports, selectingLocation, onSelectReport, onPickLocation }; });
  const [mapLoaded, setMapLoaded] = useState(false);
  const [mapError, setMapError] = useState(false);

  useEffect(() => {
    if (!container.current || mapRef.current) return;
    const map = new Map({ container: container.current, style: import.meta.env.VITE_MAP_STYLE_URL || "https://tiles.openfreemap.org/styles/positron", center: [72.8777, 19.076], zoom: 10, minZoom: 8, maxZoom: 18, maxBounds: [[72.48, 18.55], [73.5, 19.8]], attributionControl: { compact: true } });
    mapRef.current = map;
    const resizeMap = () => map.resize();
    const resizeObserver = new ResizeObserver(resizeMap);
    resizeObserver.observe(container.current);
    window.addEventListener("resize", resizeMap);
    map.addControl(new NavigationControl({ showCompass: true }), "top-right");
    const addReportLayers = () => {
      if (map.getSource("community-reports")) return;
      map.addSource("community-reports", { type: "geojson", data: { type: "FeatureCollection", features: [] }, cluster: true, clusterRadius: 42, clusterMaxZoom: 14 });
      map.addLayer({ id: "report-clusters", type: "circle", source: "community-reports", filter: ["has", "point_count"], paint: { "circle-color": "#266441", "circle-radius": ["step", ["get", "point_count"], 18, 10, 23, 30, 28], "circle-stroke-width": 2, "circle-stroke-color": "#fff" } });
      map.addLayer({ id: "report-cluster-count", type: "symbol", source: "community-reports", filter: ["has", "point_count"], layout: { "text-field": "{point_count_abbreviated}", "text-size": 11 }, paint: { "text-color": "#fff" } });
      map.addLayer({ id: "report-points", type: "circle", source: "community-reports", filter: ["!has", "point_count"], paint: { "circle-color": categoryColor as unknown as string, "circle-radius": 9, "circle-stroke-width": 2, "circle-stroke-color": "#fff" } });
      map.addLayer({ id: "report-icons", type: "symbol", source: "community-reports", filter: ["!has", "point_count"], layout: { "text-field": ["match", ["get", "category"], "accident", "!", "congestion", "≋", "closure", "×", "signal", "●", "hazard", "▲", "wrong_way", "↯", "dangerous_driving", "!", "enforcement_awareness", "P", "•"], "text-size": 10 }, paint: { "text-color": "#fff" } });
      map.addSource("user-location", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addLayer({ id: "user-location-dot", type: "circle", source: "user-location", paint: { "circle-radius": 7, "circle-color": "#3679c9", "circle-stroke-color": "#fff", "circle-stroke-width": 3 } });
      setMapError(false);
      setMapLoaded(true);
    };
    let styleReady = false;
    const loadTimeout = window.setTimeout(() => { if (!styleReady) setMapError(true); }, 15000);
    map.on("style.load", () => { styleReady = true; window.clearTimeout(loadTimeout); addReportLayers(); requestAnimationFrame(resizeMap); });
    map.on("error", (event) => { if (event.error) setMapError(true); });
    map.on("click", (event: MapLayerMouseEvent) => {
      if (current.current.selectingLocation) { current.current.onPickLocation(event.lngLat.lat, event.lngLat.lng); return; }
      const feature = map.queryRenderedFeatures(event.point, { layers: ["report-clusters", "report-points"] })[0];
      if (!feature) return;
      if (feature.layer.id === "report-clusters") {
        const source = map.getSource("community-reports") as import("maplibre-gl").GeoJSONSource;
        void source.getClusterExpansionZoom(Number(feature.properties?.cluster_id)).then((zoom) => map.easeTo({ center: (feature.geometry as { coordinates: [number, number] }).coordinates, zoom }));
      } else {
        const report = current.current.reports.find((item) => item.id === feature.properties?.id);
        if (report) current.current.onSelectReport(report);
      }
    });
    map.on("mouseenter", "report-points", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "report-points", () => { map.getCanvas().style.cursor = current.current.selectingLocation ? "crosshair" : ""; });
    map.on("mouseenter", "report-clusters", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "report-clusters", () => { map.getCanvas().style.cursor = current.current.selectingLocation ? "crosshair" : ""; });
    return () => { window.clearTimeout(loadTimeout); resizeObserver.disconnect(); window.removeEventListener("resize", resizeMap); map.remove(); mapRef.current = null; };
    // The map is initialized once; handlers read current state through the callbacks stored at creation.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const source = map?.getSource("community-reports") as import("maplibre-gl").GeoJSONSource | undefined;
    if (!source) return;
    source.setData({ type: "FeatureCollection", features: reports.map((report) => ({ type: "Feature", geometry: { type: "Point", coordinates: [report.longitude, report.latitude] }, properties: { id: report.id, category: report.category, status: report.status } })) });
  }, [reports, mapLoaded, mapRef]);

  useEffect(() => {
    const source = mapRef.current?.getSource("user-location") as import("maplibre-gl").GeoJSONSource | undefined;
    if (!source) return;
    source.setData({ type: "FeatureCollection", features: userLocation ? [{ type: "Feature", geometry: { type: "Point", coordinates: [userLocation.longitude, userLocation.latitude] }, properties: {} }] : [] });
  }, [userLocation, mapLoaded, mapRef]);

  useEffect(() => {
    const map = mapRef.current;
    if (map) map.getCanvas().style.cursor = selectingLocation ? "crosshair" : "";
  }, [selectingLocation, mapLoaded, mapRef]);

  return <div className="map-stage">
    <div ref={container} className="traffic-map" aria-label="Interactive map of Mumbai community traffic reports" />
    {!mapLoaded && !mapError && <div className="map-loading"><span className="spinner"/><b>Loading the Mumbai map…</b><small>Connecting to OpenStreetMap based map tiles.</small></div>}
    {mapError && <div className="map-error"><b>The map could not load</b><small>Check your connection and retry. Reports are still available in the list.</small><button onClick={() => { setMapError(false); mapRef.current?.setStyle(import.meta.env.VITE_MAP_STYLE_URL || "https://tiles.openfreemap.org/styles/positron"); }}>Retry map</button></div>}
    {mapLoaded && !reports.length && !loading && !error && <div className="map-empty-state"><span>⌖</span><b>No active reports nearby</b><small>There are no recent community reports in this area.</small></div>}
    {loading && <div className="map-data-loading"><span className="spinner"/> Updating reports</div>}
    {selectingLocation && <div className="pick-location-banner">Tap the map to place your report <button onClick={() => onPickLocation(NaN, NaN)}>Cancel</button></div>}
    <div className="map-attribution-note">Community reports · OpenStreetMap contributors</div>
  </div>;
}
