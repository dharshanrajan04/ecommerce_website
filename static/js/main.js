/**
 * APPLE BRAND SPICES - Core Frontend Interactions, CSRF-Safe Fetch, Cart & Modals
 */
(function () {
  window.getCsrfToken = function () {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  };

  window.showToast = function (message, category = "info") {
    let container = document.querySelector(".flash-container");
    if (!container) {
      container = document.createElement("div");
      container.className = "flash-container";
      document.body.appendChild(container);
    }
    const alert = document.createElement("div");
    alert.className = `alert alert-${category}`;
    alert.innerHTML = `<span></span><button class="alert-close" aria-label="Dismiss">&times;</button>`;
    alert.querySelector("span").textContent = message;
    alert.querySelector(".alert-close").addEventListener("click", () => alert.remove());
    container.appendChild(alert);
    setTimeout(() => alert.remove(), 5000);
  };

  // Mobile nav toggle
  const menuBtn = document.getElementById("mobileMenuBtn");
  const mainNav = document.getElementById("mainNav");
  if (menuBtn && mainNav) {
    menuBtn.addEventListener("click", () => mainNav.classList.toggle("open"));
  }

  // Modal helpers
  window.openModal = function (id) {
    const el = document.getElementById(id);
    if (el) el.classList.add("open");
  };
  window.closeModal = function (id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove("open");
  };
  document.addEventListener("click", (e) => {
    if (e.target.classList && e.target.classList.contains("modal-backdrop")) {
      e.target.classList.remove("open");
    }
  });

  // Global AJAX Add-to-Cart Handler
  window.addToCartAjax = async function (productId, quantity = 1) {
    try {
      const res = await fetch("/cart/add", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": window.getCsrfToken(),
        },
        body: JSON.stringify({ product_id: productId, quantity: Number(quantity) || 1 }),
      });
      const data = await res.json();
      if (data.requires_login && data.redirect_url) {
        window.location.href = data.redirect_url;
        return;
      }
      if (!res.ok || !data.ok) {
        window.showToast(data.error || data.message || "Could not add item to cart.", "warning");
        return;
      }
      const badges = document.querySelectorAll(".js-cart-count");
      badges.forEach((b) => {
        b.textContent = data.cart_count;
      });
      window.showToast(data.message || "Added to cart.", "success");
    } catch (err) {
      window.showToast("Network error while adding to cart.", "danger");
    }
  };
})();
