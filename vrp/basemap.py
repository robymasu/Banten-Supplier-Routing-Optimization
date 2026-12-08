"""Peta dasar bernuansa abu-biru untuk peta rute."""
import folium

# Peta dasar abu-biru: vector tiles OpenFreeMap (tanpa API key) yang diwarnai ulang di browser.
# Jika WebGL atau layanannya tidak tersedia, dipakai tile OpenStreetMap Jerman yang diberi filter.
MAP_ATTRIBUTION = ('Rute: <a href="https://routing.openstreetmap.de/">OSRM (FOSSGIS)</a>, '
                   'data &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, '
                   '<a href="https://openfreemap.org">OpenFreeMap</a> &copy; OpenMapTiles')
BASEMAP_JS = """
function loadScript(src) {
  return new Promise(function (resolve, reject) {
    var el = document.createElement("script");
    el.src = src; el.onload = resolve; el.onerror = reject;
    document.head.appendChild(el);
  });
}
window.addEventListener("load", function () {
  var map = MAPVAR;
  map.attributionControl.addAttribution("ATTR");
  var css = document.createElement("link");
  css.rel = "stylesheet"; css.href = "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.css";
  document.head.appendChild(css);
  function fallback() {
    L.tileLayer("https://tile.openstreetmap.de/{z}/{x}/{y}.png", {maxZoom: 18, className: "tile-abu-biru"}).addTo(map).bringToBack();
  }
  function grayBlueStyle(style) {
    var set = function (layer, key, value) { layer.paint = layer.paint || {}; layer.paint[key] = value; };
    style.layers.forEach(function (l) {
      var id = l.id;
      if (/^poi/.test(id)) { l.layout = l.layout || {}; l.layout.visibility = "none"; }
      else if (l.type === "background") set(l, "background-color", "#eef1f5");
      else if (/^landuse-/.test(id) && l.type === "fill") set(l, "fill-color", "#e6eaf0");
      else if (/^(park|landcover-grass|landcover-grass-park)$/.test(id)) set(l, "fill-color", "#dde6ec");
      else if (id === "landcover-wood") set(l, "fill-color", "#d2dee7");
      else if (/^water(-intermittent)?$/.test(id)) set(l, "fill-color", "#9fc5e8");
      else if (l.type === "line" && /^waterway/.test(id)) set(l, "line-color", "#9fc5e8");
      else if (id === "building") set(l, "fill-color", "#dde2e9");
      else if (id === "building-top") { set(l, "fill-color", "#e3e8ee"); set(l, "fill-outline-color", "#ced6df"); }
      else if (id === "aeroway-area") set(l, "fill-color", "#d9dfe7");
      else if (l.type === "line" && l["source-layer"] === "transportation" && !/railway|cablecar|ferry|path|pier/.test(id)) {
        var motorway = /motorway/.test(id);
        if (/casing/.test(id)) set(l, "line-color", motorway ? "#8ea9c6" : "#c9d2dd");
        else set(l, "line-color", motorway ? "#b5cce3" : "#ffffff");
      }
    });
    return style;
  }
  // peta vektor tidak jalan di iframe tanpa alamat (tampilan di dalam notebook)
  if (location.protocol === "about:") { fallback(); return; }
  loadScript("https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.js")
    .then(function () { return loadScript("https://cdn.jsdelivr.net/npm/@maplibre/maplibre-gl-leaflet@0.0.22/leaflet-maplibre-gl.js"); })
    .then(function () { return fetch("https://tiles.openfreemap.org/styles/bright"); })
    .then(function (r) { return r.json(); })
    .then(function (style) { L.maplibreGL({style: grayBlueStyle(style)}).addTo(map); })
    .catch(function (err) { console.warn("Vector basemap failed, using raster fallback:", err); fallback(); });
});
"""


MAP_CSS = """<style>
.leaflet-container { background: #eef1f5; }
.tile-abu-biru { filter: grayscale(1) sepia(.35) hue-rotate(170deg) saturate(1.6); }
</style>"""


def add_basemap(fmap) -> None:
    """Pasang peta dasar pada folium.Map yang dibuat dengan tiles=None."""
    script = BASEMAP_JS.replace("MAPVAR", fmap.get_name()).replace("ATTR", MAP_ATTRIBUTION.replace('"', '\\"'))
    fmap.get_root().header.add_child(folium.Element(MAP_CSS))
    fmap.get_root().script.add_child(folium.Element(script))
