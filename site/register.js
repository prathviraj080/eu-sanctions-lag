/* The page of open acts to keep on file: prints it, or saves the table as CSV with its links. */
"use strict";

{
  document.querySelector("#print").addEventListener("click", () => print());
  const button = document.querySelector("#register-csv");
  button.addEventListener("click", () => {
    const quote = (text) => `"${text.replaceAll('"', '""')}"`;
    const lines = [...document.querySelectorAll(".register tr")].map((row, i) => {
      const cells = [...row.cells].map((c) => c.textContent.trim());
      const link = row.querySelector("a");
      return [...cells, i ? link.href : "Official text"].map(quote).join(",");
    });
    const url = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `open-eu-acts-${button.dataset.day}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
}
