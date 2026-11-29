/* ES5 shared touch and layout helpers for the hub pages (iOS 12.5.8 Safari, Android Chrome) */
(function () {
  var listeners = [];
  var timer = null;

  // iOS Safari only shows :active pressed states when the page has a touchstart listener.
  document.addEventListener("touchstart", function () {}, true);

  function fit() {
    var stages = document.querySelectorAll(".ipad-stage");
    for (var i = 0; i < stages.length; i++) {
      var top = stages[i].getBoundingClientRect().top + (window.pageYOffset || 0);
      stages[i].style.height = Math.max(160, window.innerHeight - top) + "px";
    }
    for (var j = 0; j < listeners.length; j++) { listeners[j](); }
  }

  // During a rotation iOS 12 first reports the old size, so measure again once it settles.
  function schedule() {
    fit();
    if (timer) { clearTimeout(timer); }
    timer = setTimeout(fit, 400);
  }

  window.addEventListener("resize", schedule, false);
  window.addEventListener("orientationchange", schedule, false);
  document.addEventListener("DOMContentLoaded", schedule, false);

  window.IpadUI = {
    onLayout: function (fn) { listeners.push(fn); },
    refresh: schedule
  };
})();
