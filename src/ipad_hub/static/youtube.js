/* ES5 YouTube H.264 search & native player client for iPad Mini 2 */
(function () {
  var queryInput = document.getElementById("ytQuery");
  var searchBtn = document.getElementById("ytSearchBtn");
  var statusEl = document.getElementById("ytStatus");
  var resultsEl = document.getElementById("ytResults");
  var playerCard = document.getElementById("playerCard");
  var titleEl = document.getElementById("nowPlayingTitle");
  var videoEl = document.getElementById("ytVideo");

  function playVideo(id, title) {
    playerCard.style.display = "block";
    titleEl.textContent = title || id;
    videoEl.src = "/api/youtube/play?id=" + encodeURIComponent(id);
    videoEl.load();
    var p = videoEl.play();
    if (p && p.catch) { p.catch(function () {}); }
    window.scrollTo(0, 0);
  }

  function renderItems(items) {
    resultsEl.innerHTML = "";
    if (!items || !items.length) {
      statusEl.textContent = "No matching videos found.";
      return;
    }
    statusEl.textContent = "Tap any video to stream in H.264:";
    for (var i = 0; i < items.length; i++) {
      (function (item) {
        var card = document.createElement("a");
        card.href = "#";
        card.className = "ipad-tile";
        card.onclick = function (ev) {
          ev.preventDefault();
          playVideo(item.id, item.title);
        };
        var img = document.createElement("img");
        img.src = item.thumbnail;
        img.style.width = "100%";
        img.style.borderRadius = "8px";
        img.style.marginBottom = "8px";
        var st = document.createElement("strong");
        st.style.fontSize = "15px";
        st.textContent = item.title;
        var ch = document.createElement("span");
        ch.textContent = item.channel || "";
        card.appendChild(img);
        card.appendChild(st);
        card.appendChild(ch);
        resultsEl.appendChild(card);
      })(items[i]);
    }
  }

  function runSearch() {
    var q = queryInput.value.replace(/^\s+|\s+$/g, "");
    if (!q) { return; }
    statusEl.textContent = "Searching YouTube...";
    queryInput.blur();

    var xhr = new XMLHttpRequest();
    xhr.open("GET", "/api/youtube/search?q=" + encodeURIComponent(q), true);
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) { return; }
      if (xhr.status === 200) {
        var data = JSON.parse(xhr.responseText);
        if (data.items && data.items.length === 1 && q.indexOf("youtu") !== -1) {
          playVideo(data.items[0].id, data.items[0].title);
        }
        renderItems(data.items);
      } else {
        statusEl.textContent = "Search failed (" + xhr.status + ")";
      }
    };
    xhr.send();
  }

  searchBtn.onclick = runSearch;
  queryInput.onkeydown = function (ev) {
    if (ev.keyCode === 13) { runSearch(); }
  };
})();
