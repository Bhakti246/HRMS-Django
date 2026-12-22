(function () {
  var navToggle = document.getElementById("navToggle");
  var sidebar = document.getElementById("appSidebar");
  if (navToggle && sidebar) {
    navToggle.addEventListener("click", function () {
      sidebar.classList.toggle("is-open");
    });
  }

  document.querySelectorAll("[data-confirm]").forEach(function (button) {
    button.addEventListener("click", function (event) {
      if (!window.confirm(button.getAttribute("data-confirm"))) {
        event.preventDefault();
      }
    });
  });

  var currentPath = window.location.pathname.replace(/\/$/, "") || "/";
  document.querySelectorAll(".nav-group a, .sidebar-footer a").forEach(function (link) {
    var linkPath = new URL(link.href, window.location.origin).pathname.replace(/\/$/, "") || "/";
    if (linkPath === currentPath) {
      link.classList.add("active");
      link.setAttribute("aria-current", "page");
    }
  });

  var search = document.querySelector("[data-global-search]");
  var searchStatus = document.querySelector("[data-search-status]");
  if (search) {
    search.addEventListener("input", function () {
      var query = search.value.trim().toLowerCase();
      var rows = Array.prototype.slice.call(document.querySelectorAll(".table-wrap tbody tr, .list-row, .progress-row"));
      var visible = 0;
      rows.forEach(function (row) {
        var matches = !query || row.textContent.toLowerCase().indexOf(query) !== -1;
        row.hidden = !matches;
        if (matches) visible += 1;
      });
      if (searchStatus) {
        searchStatus.textContent = query && rows.length ? visible + " result" + (visible === 1 ? "" : "s") : "";
      }
    });
  }
})();
