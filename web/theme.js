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
    { id: "escuro", nome: "Escuro", desc: "Cinza e azul, como o modo escuro do Windows", cor: "#202020", cor2: "#4cc2ff" },
    { id: "claro", nome: "Claro", desc: "Fundo claro, fácil de ler", cor: "#f4f7fb", cor2: "#0a6fd6" },
    { id: "auto", nome: "Automático", desc: "Segue o Windows/iPad: Claro ou Escuro", cor: "#f4f7fb", cor2: "#202020" },
  ];
  const lightMq = window.matchMedia("(prefers-color-scheme: light)");
  function current() { try { return localStorage.getItem(KEY) || "reator"; } catch { return "reator"; } }
  // "auto" vira Claro ou Reator conforme o tema do sistema (Windows, iPad)
  const resolve = (id) => (id === "auto" ? (lightMq.matches ? "claro" : "escuro") : id);
  function apply(id) {
    if (!THEMES.some((t) => t.id === id)) id = "reator";
    document.documentElement.dataset.theme = resolve(id);
    document.documentElement.dataset.themeChoice = id;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", ({ claro: "#eef3f8", escuro: "#1c1c1c" })[resolve(id)] || "#02060d");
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
  document.documentElement.dataset.theme = resolve(current());
  lightMq.addEventListener?.("change", () => { if (current() === "auto") apply("auto"); });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", render);
  else render();
  window.sextaTheme = { apply, current, THEMES };
})();
