/* Copy buttons: data-copy names the element whose text, or value, goes to the clipboard. */
"use strict";

for (const button of document.querySelectorAll("[data-copy]")) {
  const label = button.innerHTML; // our own markup, never data
  button.addEventListener("click", async () => {
    const source = document.querySelector(button.dataset.copy);
    const items = source.tagName === "OL" ? [...source.children].map((li, i) => `${i + 1}. ${li.textContent.trim()}`) : null;
    try {
      await navigator.clipboard.writeText(items ? items.join("\n") : source.value ?? source.textContent.trim());
      button.textContent = "Copied";
    } catch {
      button.textContent = "Select the text and copy it";
    }
    setTimeout(() => { button.innerHTML = label; }, 1500);
  });
}
