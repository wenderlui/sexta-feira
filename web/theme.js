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
    // temas com ícones (estilo de aparelho e temas de filme/desenho, só inspirados: sem logos nem artes oficiais)
    { id: "ios", nome: "iPhone", desc: "Vidro fosco e ícones de app", cor: "#5e5ce6", cor2: "#ff9f0a", flat: true,
      icons: { tempo: "🌤️", carro: "🚗", news: "📰", cripto: "💰", cams: "📷" } },
    { id: "android", nome: "Android", desc: "Material You, cantos redondos", cor: "#d0bcff", cor2: "#7dd3a8", flat: true,
      icons: { tempo: "⛅", carro: "🚙", news: "🗞️", cripto: "💳", cams: "📹" } },
    { id: "windows", nome: "Windows", desc: "Fluent, como o Windows 11", cor: "#0067c0", cor2: "#60cdff", flat: true,
      icons: { tempo: "🌥️", carro: "🚘", news: "📄", cripto: "📈", cams: "🎦" } },
    { id: "conto", nome: "Conto de fadas", desc: "Castelo à noite, dourado e estrelas", cor: "#1b2a6b", cor2: "#f5d06f", flat: true,
      icons: { tempo: "🌈", carro: "🎠", news: "📜", cripto: "👑", cams: "🔮" } },
    { id: "heroi", nome: "Super-herói", desc: "Vermelho, dourado e quadrinhos", cor: "#c8102e", cor2: "#f2c230", flat: true,
      icons: { tempo: "⚡", carro: "🚀", news: "💥", cripto: "💎", cams: "🛡️" } },
    { id: "corrida", nome: "Corrida", desc: "Rua à noite, neon e bandeira quadriculada", cor: "#ff6b00", cor2: "#00d4ff", flat: true,
      icons: { tempo: "🌡️", carro: "🏎️", news: "📻", cripto: "💸", cams: "🎥" } },
    { id: "retro", nome: "Retrô 8-bit", desc: "Fliperama verde, letra de pixel", cor: "#0a0a0a", cor2: "#39ff14", flat: true,
      icons: { tempo: "☁️", carro: "🚕", news: "📟", cripto: "🪙", cams: "👾" } },
    { id: "natureza", nome: "Natureza", desc: "Floresta, verde e madeira", cor: "#1f3b2c", cor2: "#a3d977", flat: true,
      icons: { tempo: "🌿", carro: "🚜", news: "🍃", cripto: "🌳", cams: "🦉" } },
  ];
  const lightMq = window.matchMedia("(prefers-color-scheme: light)");
  function current() { try { return localStorage.getItem(KEY) || "reator"; } catch { return "reator"; } }
  // "auto" vira Claro ou Reator conforme o tema do sistema (Windows, iPad)
  const resolve = (id) => (id === "auto" ? (lightMq.matches ? "claro" : "escuro") : id);
  function apply(id) {
    if (!THEMES.some((t) => t.id === id)) id = "reator";
    document.documentElement.dataset.theme = resolve(id);
    document.documentElement.dataset.themeChoice = id;
    icons(resolve(id));
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", ({ claro: "#eef3f8", escuro: "#1c1c1c" })[resolve(id)] || "#02060d");
    try { localStorage.setItem(KEY, id); } catch { /* ok */ }
    window.dispatchEvent(new CustomEvent("sexta:theme", { detail: id }));
    const box = document.getElementById("themes");
    if (box) for (const b of box.children) b.setAttribute("aria-checked", String(b.dataset.theme === id));
  }
  // ícone de cada widget conforme o tema (os temas HUD não usam ícone)
  function icons(id) {
    const t = THEMES.find((x) => x.id === id) || {};
    document.documentElement.toggleAttribute("data-flat", !!t.flat);
    for (const el of document.querySelectorAll("[data-w]")) {
      const h2 = el.querySelector("h2");
      if (!h2) continue;
      let ico = h2.querySelector(".w-ico");
      if (!t.icons) { ico?.remove(); continue; }
      if (!ico) { ico = Object.assign(document.createElement("i"), { className: "w-ico" }); ico.setAttribute("aria-hidden", "true"); h2.prepend(ico); }
      ico.textContent = t.icons[el.dataset.w] || "";
    }
  }
  function render() {
    const box = document.getElementById("themes");
    if (!box || box.childElementCount) return;
    for (const t of THEMES) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "theme-opt"; b.dataset.theme = t.id;
      b.setAttribute("role", "radio");
      b.style.setProperty("--c1", t.cor); b.style.setProperty("--c2", t.cor2);
      b.innerHTML = `<i></i><b></b><small></small>${t.icons ? `<span class="t-icons" aria-hidden="true">${Object.values(t.icons).join("")}</span>` : ""}`;
      b.querySelector("b").textContent = t.nome;
      b.querySelector("small").textContent = t.desc;
      b.addEventListener("click", () => apply(t.id));
      box.append(b);
    }
    apply(current());
  }
  document.documentElement.dataset.theme = resolve(current());
  document.documentElement.toggleAttribute("data-flat", !!(THEMES.find((x) => x.id === resolve(current())) || {}).flat);
  document.addEventListener("DOMContentLoaded", () => icons(resolve(current())));
  lightMq.addEventListener?.("change", () => { if (current() === "auto") apply("auto"); });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", render);
  else render();
  window.sextaTheme = { apply, current, THEMES };
})();
