// Temas do painel. Cada tema troca só as cores de destaque (variáveis CSS);
// as cores do gráfico não mudam, porque foram escolhidas para serem legíveis.
// Fica salvo neste aparelho. Carregado no <head> para não piscar a cor antiga.
(function () {
  const KEY = "sexta.theme";
  const THEMES = [
    { id: "reator", nome: "Reator", desc: "Ciano e âmbar, o padrão", cor: "#36d6ff", cor2: "#ffb547" },
    { id: "forja", nome: "Forja", desc: "Dourado e vermelho", cor: "#ffbf47", cor2: "#ff5a4a" },
    { id: "nebula", nome: "Nébula", desc: "Violeta e rosa", cor: "#b583ff", cor2: "#ff7ad9" },
    { id: "artico", nome: "Ártico", desc: "Branco gelo", cor: "#cfe8ff", cor2: "#6ee7ff" },
  ];
  function current() { try { return localStorage.getItem(KEY) || "reator"; } catch { return "reator"; } }
  function apply(id) {
    if (!THEMES.some((t) => t.id === id)) id = "reator";
    document.documentElement.dataset.theme = id;
    try { localStorage.setItem(KEY, id); } catch { /* ok */ }
    window.dispatchEvent(new CustomEvent("sexta:theme", { detail: id }));
    const box = document.getElementById("themes");
    if (box) for (const b of box.children) b.setAttribute("aria-checked", String(b.dataset.theme === id));
  }
  function render() {
    const box = document.getElementById("themes");
    if (!box || box.childElementCount) return;
    for (const t of THEMES) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "theme-opt"; b.dataset.theme = t.id;
      b.setAttribute("role", "radio");
      b.style.setProperty("--c1", t.cor); b.style.setProperty("--c2", t.cor2);
      b.innerHTML = `<i></i><b></b><small></small>`;
      b.querySelector("b").textContent = t.nome;
      b.querySelector("small").textContent = t.desc;
      b.addEventListener("click", () => apply(t.id));
      box.append(b);
    }
    apply(current());
  }
  document.documentElement.dataset.theme = current();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", render);
  else render();
  window.sextaTheme = { apply, current, THEMES };
})();
