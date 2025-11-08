
function initMap(containerId, latInputId, lonInputId, initialLat, initialLon) {
  var map = L.map(containerId, {attributionControl: false}).setView([initialLat || 20.5937, initialLon || 78.9629], initialLat ? 12 : 5);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
  }).addTo(map);

  var marker;
  function setMarker(lat, lon) {
    if (marker) map.removeLayer(marker);
    marker = L.marker([lat, lon]).addTo(map);
  }

  map.on('click', function(e) {
    var lat = e.latlng.lat.toFixed(6);
    var lon = e.latlng.lng.toFixed(6);
    setMarker(lat, lon);
    document.getElementById(latInputId).value = lat;
    document.getElementById(lonInputId).value = lon;
  });

  var latVal = document.getElementById(latInputId).value;
  var lonVal = document.getElementById(lonInputId).value;
  if (latVal && lonVal) {
    setMarker(latVal, lonVal);
    map.setView([parseFloat(latVal), parseFloat(lonVal)], 12);
  }
}
