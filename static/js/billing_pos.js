/**
 * Shared Dynamic Billing Controller for Admin & Wholesale Dealer Portals
 * Supports searching by Product ID or Product Name, bill-specific price edits,
 * 0% default tax (adjustable), mobile-friendly card layouts, and instant PDF invoicing.
 */
(function () {
  window.initBillingPos = function (config) {
    const generateUrl = config.generateUrl;
    const isAdmin = Boolean(config.isAdmin);
    const enforceStock = Boolean(config.enforceStock);
    const billItems = [];
    let lastSearchProducts = [];
    let debounceTimer = null;

    const searchInput = document.getElementById("billingSearchInput");
    const resultsBox = document.getElementById("billingSearchResults");
    const errBox = document.getElementById("lookupError");
    const tierSelect = document.getElementById("billingPriceTier");

    function getDefaultPrice(prod) {
      if (isAdmin && tierSelect) {
        return tierSelect.value === "wholesale" ? prod.wholesale_price : prod.retail_price;
      }
      return prod.default_price;
    }

    async function runSearch() {
      const q = (searchInput.value || "").trim();
      errBox.style.display = "none";
      if (!q) {
        resultsBox.innerHTML = "";
        resultsBox.style.display = "none";
        return;
      }
      try {
        const res = await fetch(`/api/billing/search?q=${encodeURIComponent(q)}`);
        const data = await res.json();
        if (!res.ok || !data.ok) {
          errBox.textContent = data.error || "Search failed.";
          errBox.style.display = "flex";
          return;
        }
        lastSearchProducts = data.products || [];
        renderSearchResults();
      } catch (err) {
        errBox.textContent = "Network error while searching database.";
        errBox.style.display = "flex";
      }
    }

    function renderSearchResults() {
      if (!lastSearchProducts.length) {
        resultsBox.innerHTML =
          '<div style="padding:12px;color:var(--slate-500);font-size:13px;">No matching products found for your search.</div>';
        resultsBox.style.display = "block";
        return;
      }

      resultsBox.innerHTML = lastSearchProducts
        .map((p, idx) => {
          const defPrice = getDefaultPrice(p).toFixed(2);
          return `
            <div class="billing-result-item">
              <div style="display:flex;gap:10px;align-items:center;flex:1;min-width:190px;">
                <img src="${p.image_path}" alt="${p.name}" style="width:52px;height:40px;object-fit:cover;border-radius:6px;border:1px solid var(--slate-200);flex-shrink:0;">
                <div style="min-width:0;">
                  <div style="font-size:11px;font-weight:700;color:var(--blue-700);">${p.product_code} &bull; ${p.category_name}</div>
                  <div style="font-weight:700;font-size:14px;color:var(--navy-900);">${p.name}</div>
                  <div style="font-size:12px;color:var(--slate-600);" class="tabular">
                    Stock: <strong>${p.stock}</strong> &bull; Default: <strong>₹${defPrice}</strong>
                  </div>
                </div>
              </div>
              <div class="billing-result-controls">
                <div style="width:96px;">
                  <label class="form-label" style="font-size:11px;margin-bottom:2px;">Bill Price (₹)</label>
                  <input type="number" step="0.01" min="0.01" id="srPrice-${idx}" class="form-control tabular" style="padding:6px 8px;" value="${defPrice}">
                </div>
                <div style="width:76px;">
                  <label class="form-label" style="font-size:11px;margin-bottom:2px;">Qty</label>
                  <input type="number" min="1" id="srQty-${idx}" class="form-control tabular" style="padding:6px 8px;" value="1">
                </div>
                <button type="button" class="btn btn-success btn-sm" onclick="window.__billingAddResult(${idx})">+ Add</button>
              </div>
            </div>`;
        })
        .join("");
      resultsBox.style.display = "block";
    }

    window.__billingSearchNow = runSearch;
    window.__billingTierChanged = function () {
      if (lastSearchProducts.length) renderSearchResults();
    };

    window.__billingAddResult = function (idx) {
      const p = lastSearchProducts[idx];
      if (!p) return;
      const qty = parseInt(document.getElementById(`srQty-${idx}`).value, 10) || 0;
      const customPrice = parseFloat(document.getElementById(`srPrice-${idx}`).value);

      if (qty <= 0) {
        window.showToast("Quantity must be at least 1.", "warning");
        return;
      }
      if (isNaN(customPrice) || customPrice <= 0) {
        window.showToast("Unit price must be greater than zero.", "warning");
        return;
      }

      const existing = billItems.find((i) => i.product_code === p.product_code);
      const targetQty = (existing ? existing.quantity : 0) + qty;
      if (enforceStock && targetQty > p.stock) {
        window.showToast(`Available stock for ${p.product_code} is ${p.stock}.`, "warning");
        return;
      }

      if (existing) {
        existing.quantity = targetQty;
        existing.unit_price = customPrice;
      } else {
        billItems.push({
          product_code: p.product_code,
          name: p.name,
          unit_price: customPrice,
          stock: p.stock,
          quantity: qty,
        });
      }
      renderBillTable();
      window.showToast(`Added ${p.name} to bill.`, "success");
    };

    window.__billingUpdateQty = function (idx, val) {
      let q = parseInt(val, 10) || 1;
      if (q < 1) q = 1;
      if (enforceStock && q > billItems[idx].stock) {
        window.showToast(`Max available stock is ${billItems[idx].stock}.`, "warning");
        q = Math.max(1, billItems[idx].stock);
      }
      billItems[idx].quantity = q;
      renderBillTable();
    };

    window.__billingUpdatePrice = function (idx, val) {
      const p = parseFloat(val);
      if (isNaN(p) || p <= 0) {
        window.showToast("Bill price must be greater than 0.", "warning");
        renderBillTable();
        return;
      }
      billItems[idx].unit_price = p;
      renderBillTable();
    };

    window.__billingRemove = function (idx) {
      billItems.splice(idx, 1);
      renderBillTable();
    };

    function renderBillTable() {
      const tbody = document.getElementById("billItemsBody");
      if (billItems.length === 0) {
        tbody.innerHTML =
          '<tr><td colspan="6" style="text-align:center;color:var(--slate-500);">No items added yet. Search by Product ID or Name above.</td></tr>';
        recalcSummary();
        return;
      }
      tbody.innerHTML = billItems
        .map((item, idx) => {
          const sub = (item.unit_price * item.quantity).toFixed(2);
          return `<tr>
            <td data-label="Product ID"><strong>${item.product_code}</strong></td>
            <td data-label="Product Name">${item.name}</td>
            <td data-label="Unit Price (₹)"><input type="number" step="0.01" min="0.01" class="form-control tabular" style="width:92px;padding:5px 7px;" value="${item.unit_price.toFixed(2)}" onchange="window.__billingUpdatePrice(${idx}, this.value)"></td>
            <td data-label="Qty"><input type="number" min="1" ${enforceStock ? `max="${item.stock}"` : ""} class="form-control tabular" style="width:74px;padding:5px 7px;" value="${item.quantity}" onchange="window.__billingUpdateQty(${idx}, this.value)"></td>
            <td data-label="Subtotal" class="tabular"><strong>₹${sub}</strong></td>
            <td data-label="Remove"><button type="button" class="btn btn-danger btn-xs" onclick="window.__billingRemove(${idx})">Remove</button></td>
          </tr>`;
        })
        .join("");
      recalcSummary();
    }

    function recalcSummary() {
      const subtotal = billItems.reduce((acc, it) => acc + it.unit_price * it.quantity, 0);
      let discount = parseFloat(document.getElementById("billDiscount").value) || 0;
      if (discount < 0) discount = 0;
      if (discount > subtotal) discount = subtotal;
      const taxRate = Math.max(0, parseFloat(document.getElementById("billTaxRate").value) || 0);
      const taxable = subtotal - discount;
      const taxAmt = taxable * (taxRate / 100);
      const grand = taxable + taxAmt;

      document.getElementById("sumSubtotal").textContent = "₹" + subtotal.toFixed(2);
      document.getElementById("sumDiscount").textContent = "- ₹" + discount.toFixed(2);
      document.getElementById("sumTaxLabel").textContent = `Tax (${taxRate.toFixed(1).replace(/\.0$/, "")}%)`;
      document.getElementById("sumTax").textContent = "₹" + taxAmt.toFixed(2);
      document.getElementById("sumGrandTotal").textContent = "₹" + grand.toFixed(2);
    }

    window.__billingRecalc = recalcSummary;

    window.__billingSubmit = async function () {
      const errEl = document.getElementById("billGenerateError");
      errEl.style.display = "none";

      const customer_name = document.getElementById("billCustName").value.trim();
      const customer_phone = document.getElementById("billCustPhone").value.trim();
      const discount = parseFloat(document.getElementById("billDiscount").value) || 0;
      const tax_rate = parseFloat(document.getElementById("billTaxRate").value) || 0;
      const payment_status = document.getElementById("billPaymentStatus").value;
      const pricing_mode = tierSelect ? tierSelect.value : "wholesale";

      if (!customer_name || !customer_phone) {
        errEl.textContent = "Customer name and phone number are required.";
        errEl.style.display = "flex";
        return;
      }
      if (billItems.length === 0) {
        errEl.textContent = "Please add at least one product to the bill.";
        errEl.style.display = "flex";
        return;
      }

      const btn = document.getElementById("generateBillBtn");
      btn.disabled = true;
      btn.textContent = "Generating Invoice PDF...";

      try {
        const res = await fetch(generateUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": window.getCsrfToken() },
          body: JSON.stringify({
            customer_name,
            customer_phone,
            discount,
            tax_rate,
            payment_status,
            pricing_mode,
            items: billItems.map((i) => ({
              product_code: i.product_code,
              quantity: i.quantity,
              unit_price: i.unit_price,
            })),
          }),
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
          errEl.textContent = data.error || "Could not generate invoice.";
          errEl.style.display = "flex";
          return;
        }

        const inv = data.invoice;
        document.getElementById("genInvNo").textContent = inv.invoice_number;
        document.getElementById("genPrintLink").href = inv.view_url;
        document.getElementById("genPdfLink").href = inv.pdf_url;
        document.getElementById("generatedInvoiceBox").style.display = "block";

        const histBody = document.getElementById("billingHistoryBody");
        if (histBody) {
          const emptyRow = histBody.querySelector("td[colspan]");
          if (emptyRow) histBody.innerHTML = "";
          const row = document.createElement("tr");
          row.innerHTML = `
            <td data-label="Invoice #"><strong>${inv.invoice_number}</strong></td>
            <td data-label="Date">${inv.created_at}</td>
            <td data-label="Source">${config.sourceLabel || "Counter Bill"}</td>
            <td data-label="Customer">${inv.customer_name}</td>
            <td data-label="Phone">${inv.customer_phone}</td>
            <td data-label="Grand Total" class="tabular"><strong>₹${inv.grand_total.toFixed(2)}</strong></td>
            <td data-label="Status"><span class="status-badge ${inv.payment_status === "Paid" ? "status-Paid" : "status-Pending"}">${inv.payment_status}</span></td>
            <td data-label="Actions"><div style="display:flex;gap:6px;">
              <a href="${inv.view_url}" target="_blank" class="btn btn-outline btn-xs">Print</a>
              <a href="${inv.pdf_url}" class="btn btn-navy btn-xs">PDF</a>
            </div></td>`;
          histBody.prepend(row);
        }

        billItems.length = 0;
        renderBillTable();
        window.showToast(`Invoice ${inv.invoice_number} generated and saved!`, "success");
      } catch (err) {
        errEl.textContent = "Network error while generating bill.";
        errEl.style.display = "flex";
      } finally {
        btn.disabled = false;
        btn.textContent = "Generate Bill & Save Invoice";
      }
    };

    if (searchInput) {
      searchInput.addEventListener("input", () => {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(runSearch, 220);
      });
      searchInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          runSearch();
        }
      });
    }

    recalcSummary();
  };
})();
