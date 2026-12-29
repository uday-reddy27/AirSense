// Apply the saved theme before first paint to avoid a flash.
try {
  var t = localStorage.getItem("airsense-theme");
  if (!t) t = "light";
  document.documentElement.dataset.theme = t;
} catch (e) {}
