/* QUÂN MUSE — Frontend Controller */
const STATE = {
  skills: [],
  selectedSkillId: "sk01_finance_rpm",
  voices: [],
  characters: [],
  settings: {},
  mcpConfig: {},
  imgRefPaths: [],
  vidPairPaths: [],
  charUploadPaths: [],
  mergeBgmPath: "",
  audioBgmPath: "",
  libFilter: "ALL",
  outputDir: "",
  accounts: [],
  accountGroups: ["Kho Chính", "Kho Dự Phòng"],
  selectedAccGroup: "ALL",
  imgStatusFilter: "ALL",
  vidStatusFilter: "ALL",
  imgViewMode: "table",
  vidViewMode: "table",
  charCatFilter: "ALL",
};

const VIEW_META = {
  dashboard: ["Tổng Quan", "Bàn điều khiển trung tâm & thống kê hiệu suất 7 ngày trực tiếp"],
  image: ["Tạo Ảnh AI", "Tạo đơn, hàng loạt (SLL Prompt), hỗ trợ khoá nhân vật @tag"],
  video: ["Tạo Video AI", "Tạo video 5s–30s (T2V / I2V / SLL Folder ghép Ảnh ← Cảnh tự động)"],
  tutvip: ["TUT VIP · 22 Skill PRO", "Xưởng 1-Chạm tự động chạy đủ 7 bước A→Z ra MP4 -14 LUFS + 3 Thumbnail + 20 Tags"],
  characters: ["Gói Nhân Vật (@tag)", "Khoá chặt khuôn mặt, trang phục, bối cảnh xuyên suốt 100 cảnh phim"],
  accounts: ["Tài Khoản & Xoay Pool", "Quản lý Kho Tài Khoản AI / API Key, phân nhóm kho, kiểm tra LIVE & tự động xoay khi chạm hạn mức"],
  library: ["Kho Media", "Xem trước, lọc và mở toàn bộ ảnh & video thành phẩm"],
  audio: ["Âm Thanh & Ghép Clip FFmpeg", "Ghép nhiều clip MP4 mượt mà, chuẩn hoá -14 LUFS & trộn nhạc nền Auto-Ducking"],
  logs: ["Nhật Ký Hệ Thống", "Theo dõi tiến trình FFmpeg, TTS và AI theo thời gian thực"],
  settings: ["Cài Đặt", "6 chủ đề chuẩn Mac, API Key tuỳ chọn, 12 biến tên tệp, MCP & Thú cưng"],
};

const THEMES = ["ocean-slate", "nebula-purple", "pearl-light", "emerald-dark", "amber-dark", "titan-gray"];
const FNAME_VARS = ["{ngay}", "{gio}", "{stt}", "{prompt}", "{model}", "{tile}", "{loai}", "{skill}", "{ngonngu}", "{giay}", "{tag}", "{uid}"];

function esc(s) {
  return String(s || "").replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
}

function jsArg(s) {
  return esc(JSON.stringify(String(s || "")));
}

function fileUrl(p) {
  return `/api/file?path=${encodeURIComponent(p)}`;
}

function toast(msg) {
  const box = document.getElementById("toast-box");
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3600);
}

async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}

function switchView(view) {
  document.querySelectorAll(".nav-item").forEach(el => el.classList.toggle("active", el.dataset.view === view));
  document.querySelectorAll(".view-section").forEach(el => el.classList.toggle("active", el.id === `view-${view}`));
  const [title, sub] = VIEW_META[view] || ["QUÂN MUSE", ""];
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;

  if (view === "dashboard") loadDashboard();
  if (view === "image" || view === "video") loadJobs();
  if (view === "video") loadVideoAccounts();
  if (view === "tutvip") loadProjects();
  if (view === "characters") loadCharacters();
  if (view === "accounts") loadAccounts();
  if (view === "library") loadLibrary();
  if (view === "audio") loadMediaToolsHistory();
  if (view === "logs") loadLogs();
  if (view === "settings") loadSettings();
}

function setupPills(groupId, onChange) {
  const g = document.getElementById(groupId);
  if (!g) return;
  g.querySelectorAll(".pill").forEach(p => {
    p.addEventListener("click", () => {
      g.querySelectorAll(".pill").forEach(x => x.classList.remove("active"));
      p.classList.add("active");
      if (onChange) onChange(p.dataset.val);
    });
  });
}

function getPillVal(groupId, fallback = "") {
  const a = document.querySelector(`#${groupId} .pill.active`);
  return a ? a.dataset.val : fallback;
}

function setPillVal(groupId, val) {
  document.querySelectorAll(`#${groupId} .pill`).forEach(p => {
    p.classList.toggle("active", p.dataset.val === val);
  });
}

/* ---------------- DASHBOARD ---------------- */
async function loadDashboard() {
  try {
    const d = await api("/api/dashboard");
    STATE.outputDir = d.output_dir;
    document.getElementById("kpi-total").textContent = d.stats.total_jobs;
    document.getElementById("kpi-images").textContent = d.stats.images_done;
    document.getElementById("kpi-videos").textContent = d.stats.videos_done;
    document.getElementById("kpi-rate").textContent = d.stats.success_rate + "%";
    document.getElementById("kpi-hw-sub").textContent = `Đang chạy: ${d.stats.running} luồng`;
    document.getElementById("sb-running").textContent = `${d.stats.running} job`;
    const sbAcc = document.getElementById("sb-accounts");
    if (sbAcc) sbAcc.textContent = `${d.stats.accounts_live || 0}/${d.stats.accounts_total || 0} LIVE`;
    const topSt = document.getElementById("top-status-pill");
    if (topSt) topSt.textContent = d.stats.running > 0 ? `🔵 Đang chạy · ${d.stats.running} job` : `🟢 Sẵn sàng · 0 job`;
    const topAcc = document.getElementById("top-acc-pill");
    if (topAcc) topAcc.textContent = `🛡️ ${d.stats.accounts_total || 0} tài khoản`;
    const dChar = document.getElementById("dash-char-sub");
    if (dChar) dChar.textContent = `${d.stats.characters_count || 0} gói @tag`;
    const dAcc = document.getElementById("dash-acc-sub");
    if (dAcc) dAcc.textContent = `${d.stats.accounts_live || 0}/${d.stats.accounts_total || 0} LIVE sẵn sàng`;
    document.getElementById("sb-ffmpeg").textContent = d.hardware.ffmpeg_ready ? "Sẵn sàng" : "Thiếu FFmpeg";
    document.getElementById("sb-ffmpeg").className = "badge " + (d.hardware.ffmpeg_ready ? "badge-done" : "badge-err");
    document.getElementById("dash-hw-info").textContent =
      `Hệ điều hành: ${d.hardware.os} · CPU: ${d.hardware.cpu_cores} nhân · RAM: ${d.hardware.ram_gb} GB · NVENC GPU: ${d.hardware.nvenc_ready ? "Có" : "CPU x264"} · Output: ${d.output_dir}`;

    // 7-day chart
    const maxC = Math.max(1, ...d.chart_7d.map(x => x.count));
    document.getElementById("chart-7d").innerHTML = d.chart_7d.map(c => {
      const h = Math.round((c.count / maxC) * 100);
      return `<div class="chart-col">
        <div class="chart-val">${c.count}</div>
        <div class="chart-bar-track"><div class="chart-bar-fill" style="height:${h}%"></div></div>
        <div class="chart-lbl">${c.label}</div>
      </div>`;
    }).join("");

    // Recent table
    const tb = document.getElementById("dash-recent-tbody");
    const rows = d.recent_jobs || [];
    if (!rows.length) {
      tb.innerHTML = `<tr><td colspan="7" class="muted">Chưa có tác vụ nào. Hãy thử Tạo Ảnh, Tạo Video hoặc chạy Xưởng 22 Skill!</td></tr>`;
    } else {
      tb.innerHTML = rows.map(j => `<tr>
        <td><span class="badge badge-tag">${esc(j.type)}</span></td>
        <td>${statusBadge(j.status)}</td>
        <td>${esc(j.aspect)}</td>
        <td class="muted">${esc(j.provider_used || j.model)}</td>
        <td style="max-width:300px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(j.prompt)}</td>
        <td>${j.elapsed ? j.elapsed + "s" : "-"}</td>
        <td>${j.output_path ? `<button class="btn btn-sm" onclick="previewMedia(${jsArg(j.type)},${jsArg(j.output_path)},${jsArg(j.prompt)})">Xem</button>` : "-"}</td>
      </tr>`).join("");
    }
  } catch (e) {
    console.error(e);
  }
}

function statusBadge(st) {
  if (st === "DONE") return `<span class="badge badge-done">✓ Xong</span>`;
  if (st === "RUNNING") return `<span class="badge badge-run">⏳ Đang chạy</span>`;
  if (st === "ERROR") return `<span class="badge badge-err">✕ Lỗi</span>`;
  return `<span class="badge badge-queue">• Chờ</span>`;
}

/* ---------------- IMAGE & VIDEO JOBS ---------------- */
async function loadJobs() {
  try {
    const d = await api("/api/jobs");
    const allImgs = d.jobs.filter(j => j.type === "IMAGE");
    const allVids = d.jobs.filter(j => j.type === "VIDEO");

    // Update counter pills
    const setText = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };
    setText("img-cnt-all", `Tổng: ${allImgs.length}`);
    setText("img-cnt-run", `Đang chạy (${allImgs.filter(x => x.status === "RUNNING").length})`);
    setText("img-cnt-done", `Xong (${allImgs.filter(x => x.status === "DONE").length})`);
    setText("img-cnt-err", `Lỗi (${allImgs.filter(x => x.status === "ERROR").length})`);
    setText("vid-cnt-all", `Tổng: ${allVids.length}`);
    setText("vid-cnt-run", `Đang chạy (${allVids.filter(x => x.status === "RUNNING").length})`);
    setText("vid-cnt-done", `Xong (${allVids.filter(x => x.status === "DONE").length})`);
    setText("vid-cnt-err", `Lỗi (${allVids.filter(x => x.status === "ERROR").length})`);

    const imgQ = (document.getElementById("img-search")?.value || "").toLowerCase();
    const vidQ = (document.getElementById("vid-search")?.value || "").toLowerCase();
    const imgs = allImgs.filter(j =>
      (STATE.imgStatusFilter === "ALL" || j.status === STATE.imgStatusFilter) &&
      (!imgQ || (j.prompt || "").toLowerCase().includes(imgQ) || (j.provider_used || "").toLowerCase().includes(imgQ))
    );
    const vids = allVids.filter(j =>
      (STATE.vidStatusFilter === "ALL" || j.status === STATE.vidStatusFilter) &&
      (!vidQ || (j.prompt || "").toLowerCase().includes(vidQ) || (j.provider_used || "").toLowerCase().includes(vidQ))
    );

    // Render Grid Views too
    const imgGrid = document.getElementById("img-grid-wrap");
    if (imgGrid) {
      imgGrid.innerHTML = imgs.length ? imgs.map(j => `
        <div class="media-card">
          ${j.output_path ? `<img class="media-thumb" src="${fileUrl(j.output_path)}" onclick="previewMedia('IMAGE',${jsArg(j.output_path)},${jsArg(j.prompt)})" />`
            : `<div class="media-thumb" style="display:flex;align-items:center;justify-content:center;">${statusBadge(j.status)}</div>`}
          <div class="media-body">
            <div class="row-flex" style="justify-content:space-between;">${statusBadge(j.status)}<span class="muted">${esc(j.aspect)}</span></div>
            <div class="media-prompt">${esc(j.prompt)}</div>
            <div class="row-flex">
              ${j.output_path ? `<button class="btn btn-sm" onclick="sendImageToVideo(${jsArg(j.output_path)},${jsArg(j.prompt)})">🎬 I2V</button>` : ""}
              ${j.output_path ? `<button class="btn btn-sm" onclick="openExplorer(${jsArg(j.output_path)})">📂</button>` : ""}
            </div>
          </div>
        </div>`).join("") : `<div class="muted">Không có ảnh phù hợp bộ lọc.</div>`;
    }
    const vidGrid = document.getElementById("vid-grid-wrap");
    if (vidGrid) {
      vidGrid.innerHTML = vids.length ? vids.map(j => `
        <div class="media-card">
          ${j.thumbnail_path ? `<img class="media-thumb" src="${fileUrl(j.thumbnail_path)}" onclick="previewMedia('VIDEO',${jsArg(j.output_path)},${jsArg(j.prompt)})" />`
            : `<div class="media-thumb" style="display:flex;align-items:center;justify-content:center;">${statusBadge(j.status)}</div>`}
          <div class="media-body">
            <div class="row-flex" style="justify-content:space-between;">${statusBadge(j.status)}<span class="muted">${esc(j.aspect)} · ${j.duration || 5}s</span></div>
            <div class="media-prompt">${esc(j.prompt)}</div>
            <div class="row-flex">
              ${j.output_path ? `<button class="btn btn-sm btn-primary" onclick="previewMedia('VIDEO',${jsArg(j.output_path)},${jsArg(j.prompt)})">▶ Phát</button>` : ""}
              ${j.output_path ? `<button class="btn btn-sm" onclick="addPathToMerger(${jsArg(j.output_path)})">✂️</button>` : ""}
            </div>
          </div>
        </div>`).join("") : `<div class="muted">Không có video phù hợp bộ lọc.</div>`;
    }

    document.getElementById("img-jobs-tbody").innerHTML = imgs.length ? imgs.map((j, i) => `<tr>
      <td>${imgs.length - i}</td>
      <td>${statusBadge(j.status)}<div class="muted">${j.elapsed ? j.elapsed + "s" : ""}</div></td>
      <td>${j.output_path ? `<img class="thumb-mini" src="${fileUrl(j.output_path)}" onclick="previewMedia('IMAGE',${jsArg(j.output_path)},${jsArg(j.prompt)})" />` : "-"}</td>
      <td><span class="badge badge-tag">${esc(j.aspect)}</span><div class="muted">${j.width || ""}×${j.height || ""}</div></td>
      <td class="muted">${esc(j.provider_used || "")}<div style="font-size:11px;">🛡️ ${esc(j.account_name || "studio_free_01")} · ${esc(j.proxy_used || "Direct IP")}</div></td>
      <td style="max-width:320px;">${esc(j.prompt)}${j.error ? `<div style="color:#f87171;font-size:11px;">${esc(j.error)}</div>` : ""}</td>
      <td>
        <div class="row-flex">
          ${j.output_path ? `<button class="btn btn-sm" title="Chuyển ảnh này sang Tạo Video I2V" onclick="sendImageToVideo(${jsArg(j.output_path)},${jsArg(j.prompt)})">🎬</button>` : ""}
          ${j.output_path ? `<button class="btn btn-sm" title="Mở trong Windows Explorer" onclick="openExplorer(${jsArg(j.output_path)})">📂</button>` : ""}
          <button class="btn btn-sm btn-danger" onclick="deleteJob(${jsArg(j.id)})">✕</button>
        </div>
      </td>
    </tr>`).join("") : `<tr><td colspan="7" class="muted">Chưa có ảnh nào. Nhập prompt ở trên và bấm Tạo Ảnh Ngay!</td></tr>`;

    document.getElementById("vid-jobs-tbody").innerHTML = vids.length ? vids.map((j, i) => `<tr>
      <td>${vids.length - i}</td>
      <td>${statusBadge(j.status)}<div class="muted">${j.elapsed ? j.elapsed + "s" : ""}</div></td>
      <td>${j.thumbnail_path ? `<img class="thumb-mini" src="${fileUrl(j.thumbnail_path)}" onclick="previewMedia('VIDEO',${jsArg(j.output_path)},${jsArg(j.prompt)})" />` : (j.output_path ? `<button class="btn btn-sm" onclick="previewMedia('VIDEO',${jsArg(j.output_path)},${jsArg(j.prompt)})">▶ Phát</button>` : "-")}</td>
      <td><span class="badge badge-tag">${esc(j.aspect)} · ${j.duration || 5}s</span><div class="muted">${esc(j.resolution || "720p")} · ${esc(j.model || "")}</div></td>
      <td class="muted">${esc(j.provider_used || "")}<div style="font-size:11px;">🛡️ ${esc(j.account_name || "—")}</div></td>
      <td>${esc(j.proxy_used || "—")}</td>
      <td style="max-width:320px;" ondblclick="editVideoPrompt(${jsArg(j.id)},${jsArg(j.prompt)})">${esc(j.prompt)}${j.error ? `<div style="color:#f87171;font-size:11px;">${esc(j.error)}</div>` : ""}</td>
      <td>
        <div class="row-flex">
          ${j.output_path ? `<button class="btn btn-sm btn-primary" onclick="previewMedia('VIDEO',${jsArg(j.output_path)},${jsArg(j.prompt)})">▶</button>` : ""}
          ${j.output_path ? `<button class="btn btn-sm" title="Thêm vào bàn Ghép Clip" onclick="addPathToMerger(${jsArg(j.output_path)})">✂️</button>` : ""}
          ${j.output_path ? `<button class="btn btn-sm" onclick="openExplorer(${jsArg(j.output_path)})">📂</button>` : ""}
          <button class="btn btn-sm btn-danger" onclick="deleteJob(${jsArg(j.id)})">✕</button>
        </div>
      </td>
    </tr>`).join("") : `<tr><td colspan="8" class="muted">Chưa có video nào. Nhập prompt ở trên và bấm Tạo Video Ngay!</td></tr>`;
  } catch (e) { console.error(e); }
}

async function submitImageJobs() {
  const rawLines = document.getElementById("img-prompt").value.split(/\r?\n/).map(x => x.trim()).filter(Boolean);
  if (!rawLines.length) return toast("Vui lòng nhập ít nhất 1 prompt ảnh!");
  const colorMap = {
    US: ", Hollywood American cinematic color grading",
    VN: ", warm authentic Vietnamese film aesthetic",
    JP: ", Japanese soft cinema pastel tone",
    KR: ", Korean clean editorial lighting",
    TQ: ", vibrant East Asian epic cinema palette",
  };
  const cTag = colorMap[getPillVal("img-color-pills", "")] || "";
  const gridN = Number(getPillVal("img-grid-pills", "1"));
  const prompts = [];
  rawLines.forEach(ln => {
    for (let k = 0; k < gridN; k++) prompts.push(ln + cTag);
  });
  const useDir = document.getElementById("img-use-custom-dir")?.checked;
  const customDir = useDir ? (document.getElementById("img-custom-dir")?.value.trim() || null) : null;
  const useDelay = document.getElementById("img-use-delay")?.checked;
  try {
    await api("/api/jobs/image", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompts,
        provider: getPillVal("img-provider-pills", "auto"),
        aspect: getPillVal("img-aspect-pills", "16:9"),
        quality: getPillVal("img-quality-pills", "2K"),
        ref_images: STATE.imgRefPaths,
        custom_output_dir: customDir,
        delay_min: useDelay ? Number(document.getElementById("img-delay-min")?.value || 1) : 0,
        delay_max: useDelay ? Number(document.getElementById("img-delay-max")?.value || 3) : 0,
      }),
    });
    toast(`Đã đẩy ${prompts.length} tác vụ Tạo Ảnh vào hàng đợi!`);
    loadJobs();
  } catch (e) { toast("Lỗi: " + e.message); }
}

function toggleJobView(type) {
  if (type === "IMAGE") {
    STATE.imgViewMode = STATE.imgViewMode === "table" ? "grid" : "table";
    document.getElementById("img-table-wrap").style.display = STATE.imgViewMode === "table" ? "block" : "none";
    document.getElementById("img-grid-wrap").style.display = STATE.imgViewMode === "grid" ? "grid" : "none";
    document.getElementById("btn-img-viewmode").textContent = STATE.imgViewMode === "table" ? "⊞ Lưới" : "☰ Bảng";
  } else {
    STATE.vidViewMode = STATE.vidViewMode === "table" ? "grid" : "table";
    document.getElementById("vid-table-wrap").style.display = STATE.vidViewMode === "table" ? "block" : "none";
    document.getElementById("vid-grid-wrap").style.display = STATE.vidViewMode === "grid" ? "grid" : "none";
    document.getElementById("btn-vid-viewmode").textContent = STATE.vidViewMode === "table" ? "⊞ Lưới" : "☰ Bảng";
  }
}

async function retryErrorJobs(type) {
  const res = await api(`/api/jobs/retry-errors?job_type=${type}`, { method: "POST" });
  toast(`Đã chạy lại ${res.retried} dòng bị lỗi!`);
  loadJobs();
}

async function clearErrorJobs(type) {
  await api(`/api/jobs?job_type=${type}&only_errors=true`, { method: "DELETE" });
  toast("Đã xoá các dòng lỗi.");
  loadJobs();
}

function switchTutMode(mode, btn) {
  document.querySelectorAll("#tut-mode-tabs .tab-btn").forEach(b => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  document.getElementById("tut-pane-skills").style.display = mode === "skills" ? "block" : "none";
  document.getElementById("tut-pane-turbo").style.display = mode === "turbo" ? "block" : "none";
}

async function submitTurboBatch() {
  const lines = document.getElementById("turbo-prompts").value.split(/\r?\n/).map(x => x.trim()).filter(Boolean);
  if (!lines.length) return toast("Dán ít nhất 1 dòng kịch bản vào ô TUT VIP TURBO!");
  try {
    await api("/api/jobs/video", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompts: lines,
        model: "TUT VIP Turbo",
        aspect: getPillVal("turbo-aspect-pills", "9:16"),
        duration: Number(getPillVal("turbo-dur-pills", "5")),
        resolution: "720p",
        source_tag: "tutvip",
      }),
    });
    toast(`🚀 Đã đẩy ${lines.length} cảnh TUT VIP TURBO! Chuyển sang Tạo Video để theo dõi tiến độ.`);
    switchView("video");
  } catch (e) { toast("Lỗi: " + e.message); }
}

function openGuidedTour() {
  openModal(`
    <div class="card-header"><strong>🧭 Tour Cầm Tay Chỉ Việc 6 Bước — QUÂN MUSE</strong><button class="btn btn-sm" onclick="closeModal()">✕</button></div>
    <div style="display:flex; flex-direction:column; gap:10px; font-size:13px;">
      <div class="card" style="margin:0;"><strong>Bước 1 — Đo Máy & Chọn Chủ Đề:</strong> Bấm <code>⚙ Đo Máy</code> ở góc dưới trái để tự tối ưu số luồng CPU/GPU, đổi 6 màu nền Mac ở nút <code>🎨 Giao Diện</code>.</div>
      <div class="card" style="margin:0;"><strong>Bước 2 — Khoá Nhân Vật (@tag):</strong> Vào <code>👤 Gói Nhân Vật</code>, tạo hoặc chọn thư mục ảnh để tạo <code>@tag</code> đồng nhất khuôn mặt.</div>
      <div class="card" style="margin:0;"><strong>Bước 3 — Tạo Ảnh & Video Hàng Loạt:</strong> Vào <code>🖼️ Tạo Ảnh</code> hoặc <code>🎬 Tạo Video</code>, gõ prompt kèm <code>@tag</code> hoặc nạp tệp <code>.txt</code> chạy hàng loạt.</div>
      <div class="card" style="margin:0;"><strong>Bước 4 — Xưởng 22 Skill 1-Chạm (7 Bước A→Z):</strong> Vào <code>⚡ TUT VIP · 22 Skill</code>, chọn 1 Skill + giọng đọc rồi bấm <strong>⚡ 1-CHẠM RA VIDEO HOÀN CHỈNH</strong>.</div>
      <div class="card" style="margin:0;"><strong>Bước 5 — Ghép Clip & Chuẩn Hoá -14 LUFS:</strong> Vào <code>✂️ Âm Thanh & Ghép Clip</code> để nối clip, trộn nhạc nền Auto-Ducking và xuất MP4 chuẩn YouTube.</div>
      <div class="card" style="margin:0;"><strong>Bước 6 — Trợ Lý Thú Cưng AI & MCP:</strong> Bấm chú mèo góc dưới phải để viết prompt 1 chạm, hoặc vào <code>Cài Đặt → MCP</code> kết nối với Antigravity/Claude/Cursor.</div>
    </div>
  `);
}

function updateVideoSummary() {
  const summary = document.getElementById("vid-summary");
  const select = document.getElementById("vid-account-select");
  summary.textContent = [
    document.getElementById("vid-model").value,
    getPillVal("vid-aspect-pills", "16:9").replace("auto", "Theo prompt"),
    getPillVal("vid-dur-pills", "5") + "s",
    getPillVal("vid-res-pills", "720p"),
    select.selectedOptions[0]?.text || "Tự xoay",
  ].join(" · ");
}

async function loadVideoAccounts() {
  const select = document.getElementById("vid-account-select");
  try {
    const { accounts } = await api("/api/accounts");
    const previous = select.value;
    select.replaceChildren(new Option("🤖 Tự xoay từ Kho Tài Khoản", "AUTO"));
    for (const account of accounts) {
      if (account.video_api_eligible && account.enabled && account.status === "LIVE") {
        select.add(new Option(account.name, account.id));
      }
    }
    if ([...select.options].some(option => option.value === previous)) select.value = previous;
    updateVideoSummary();
  } catch (error) { toast(error.message); }
}

async function editVideoPrompt(id, oldPrompt) {
  const prompt = window.prompt("Sửa prompt video", oldPrompt);
  if (!prompt?.trim()) return;
  const rerun = window.confirm("Chạy lại ngay? Chọn Cancel để chỉ lưu prompt.");
  try {
    await api(`/api/jobs/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt, rerun }),
    });
    await loadJobs();
    await loadVideoAccounts();
  } catch (error) { toast(error.message); }
}

async function submitVideoJobs() {
  const mode = getPillVal("vid-mode-pills", "single");
  const lines = document.getElementById("vid-prompt").value.split(/\r?\n/).map(x => x.trim()).filter(Boolean);
  if (!lines.length) return toast("Vui lòng nhập ít nhất 1 prompt video!");
  try {
    const result = await api("/api/jobs/video", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompts: mode === "single" ? [lines.join("\n")] : lines,
        mode,
        model: document.getElementById("vid-model").value,
        engine: document.getElementById("vid-engine").value,
        account_id: document.getElementById("vid-engine").value === "mg_muse_web" ? "AUTO" : document.getElementById("vid-account-select").value,
        copies: Number(document.getElementById("vid-copies").value),
        custom_output_dir: document.getElementById("vid-output-enabled").checked ? document.getElementById("vid-output").value.trim() || null : null,
        delay_min: document.getElementById("vid-delay").checked ? Number(document.getElementById("vid-delay-min").value) : 0,
        delay_max: document.getElementById("vid-delay").checked ? Number(document.getElementById("vid-delay-max").value) : 0,
        motion: getPillVal("vid-motion-pills", "auto"),
        aspect: getPillVal("vid-aspect-pills", "16:9"),
        duration: Number(getPillVal("vid-dur-pills", "5")),
        resolution: getPillVal("vid-res-pills", "720p"),
        pair_images: STATE.vidPairPaths,
      }),
    });
    toast(`Đã đẩy ${result.created} tác vụ Tạo Video vào hàng đợi!`);
    loadJobs();
  } catch (e) { toast("Lỗi: " + e.message); }
}

function sendImageToVideo(imgPath, prompt) {
  STATE.vidPairPaths = [imgPath];
  document.getElementById("vid-pair-list").innerHTML = `<span class="badge badge-done">1 ảnh I2V đã gắn</span>`;
  document.getElementById("vid-prompt").value = prompt;
  switchView("video");
  toast("Đã chuyển ảnh sang bàn dựng Tạo Video (I2V)!");
}

async function stopAllJobs() {
  await api("/api/jobs/stop", { method: "POST" });
  toast("Đã gửi lệnh dừng các job đang chờ.");
}

async function deleteJob(id) {
  await api(`/api/jobs/${id}`, { method: "DELETE" });
  loadJobs();
}

async function clearJobs(type) {
  await api(`/api/jobs?job_type=${type}`, { method: "DELETE" });
  loadJobs();
  toast("Đã xoá danh sách.");
}

async function runPromptTool(textareaId, mode) {
  const el = document.getElementById(textareaId);
  if (!el.value.trim()) return toast("Nhập prompt trước khi dùng công cụ AI.");
  try {
    const res = await api("/api/prompt/tool", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: el.value, mode }),
    });
    el.value = res.result;
    toast(`Xong (${res.provider})`);
  } catch (e) { toast("Lỗi: " + e.message); }
}

/* ---------------- TUT VIP 22 SKILL ---------------- */
async function loadSkillsAndVoices() {
  try {
    const s = await api("/api/skills");
    STATE.skills = s.skills || [];
    renderSkillsGrid();
    const v = await api("/api/voices");
    STATE.voices = v.voices || [];
    document.getElementById("sb-voices").textContent = `${STATE.voices.length} Giọng`;
    filterVoicesSelect();
  } catch (e) { console.error(e); }
}

function renderSkillsGrid() {
  const q = (document.getElementById("skill-search")?.value || "").toLowerCase();
  const list = STATE.skills.filter(s =>
    !q || s.name.toLowerCase().includes(q) || s.category.toLowerCase().includes(q) || s.code.toLowerCase().includes(q)
  );
  document.getElementById("skills-grid").innerHTML = list.map(s => `
    <div class="skill-card ${s.id === STATE.selectedSkillId ? "active" : ""}" onclick="selectSkill('${s.id}')">
      <div class="skill-top">
        <span class="skill-code" style="background:${s.accent}">${s.code} · ${s.aspect}</span>
        <span class="muted">${esc(s.badge)}</span>
      </div>
      <div class="skill-name">${esc(s.name)}</div>
      <div class="skill-desc">${esc(s.description)}</div>
    </div>
  `).join("");
}

function selectSkill(id) {
  STATE.selectedSkillId = id;
  const s = STATE.skills.find(x => x.id === id);
  if (s) {
    document.getElementById("selected-skill-banner").textContent = `Đang chọn: ${s.code} - ${s.name}`;
    document.getElementById("tut-aspect").value = s.aspect;
  }
  renderSkillsGrid();
}

function suggestSkillTopic() {
  const s = STATE.skills.find(x => x.id === STATE.selectedSkillId) || STATE.skills[0];
  if (!s) return;
  const t = s.sample_topics[Math.floor(Math.random() * s.sample_topics.length)];
  document.getElementById("tut-topic").value = t;
  toast("Đã gợi ý đề tài chuẩn Skill!");
}

function filterVoicesSelect() {
  const country = document.getElementById("tut-voice-country").value;
  const filtered = country === "ALL" ? STATE.voices : STATE.voices.filter(v => v.country_code === country);
  const sel = document.getElementById("tut-voice");
  sel.innerHTML = filtered.map(v => `<option value="${esc(v.id)}">${esc(v.id)} (${esc(v.gender)} · ${esc(v.country)})</option>`).join("");
}

async function previewSelectedVoice() {
  const voice = document.getElementById("tut-voice").value;
  if (!voice) return;
  toast("Đang tạo giọng nghe thử...");
  try {
    const res = await api("/api/tts/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: "Xin chào! Đây là giọng đọc AI chất lượng cao từ QUÂN MUSE.", voice }),
    });
    const player = document.getElementById("voice-preview-player");
    player.src = res.url;
    player.style.display = "block";
    player.play();
  } catch (e) { toast("Lỗi nghe thử: " + e.message); }
}

async function runSkillPipeline() {
  const topic = document.getElementById("tut-topic").value.trim();
  const voice = document.getElementById("tut-voice").value || "vi-VN-HoaiMyNeural";
  const num_scenes = Number(document.getElementById("tut-scenes").value || 4);
  const aspect = document.getElementById("tut-aspect").value || "16:9";
  const provider = document.getElementById("tut-provider").value || "auto";
  const character_tag = document.getElementById("tut-char-tag").value || "";
  try {
    await api("/api/skill/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        skill_id: STATE.selectedSkillId,
        topic,
        voice,
        num_scenes,
        aspect,
        resolution: "720p",
        provider,
        character_tag,
      }),
    });
    toast("⚡ Đã khởi chạy Xưởng 7 Bước A→Z! Theo dõi tiến độ ngay bên dưới.");
    loadProjects();
  } catch (e) { toast("Lỗi: " + e.message); }
}

async function loadProjects() {
  try {
    const d = await api("/api/projects");
    const box = document.getElementById("projects-container");
    if (!d.projects || !d.projects.length) {
      box.innerHTML = `<div class="muted">Chưa có dự án nào. Chọn 1 Skill ở trên và bấm "⚡ 1-CHẠM RA VIDEO HOÀN CHỈNH"!</div>`;
      return;
    }
    box.innerHTML = d.projects.map(p => {
      const pct = Math.min(100, Math.round(((p.step || 0) / 7) * 100));
      return `<div class="card" style="background:var(--bg-input); margin-bottom:14px;">
        <div class="card-header">
          <div>
            <span class="badge badge-tag">${esc(p.skill_code)}</span>
            <strong style="margin-left:6px;">${esc(p.title)}</strong>
            <span style="margin-left:8px;">${statusBadge(p.status)}</span>
          </div>
          <div class="row-flex">
            ${p.final_video ? `<button class="btn btn-sm btn-primary" onclick="previewMedia('VIDEO',${jsArg(p.final_video)},${jsArg(p.title)})">▶ Xem Video MP4</button>` : ""}
            ${p.project_dir ? `<button class="btn btn-sm" onclick="openExplorer(${jsArg(p.project_dir)})">📂 Thư mục dự án</button>` : ""}
          </div>
        </div>
        <div class="muted">${esc(p.step_label || "")}</div>
        <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>

        ${p.thumbnails && p.thumbnails.length ? `
          <div style="margin:10px 0;">
            <div class="field-label">3 ẢNH BÌA THUMBNAIL 1920×1080:</div>
            <div class="row-flex">${p.thumbnails.map(t => `<img class="thumb-mini" style="width:128px;height:72px;" src="${fileUrl(t)}" onclick="previewMedia('IMAGE',${jsArg(t)},'Thumbnail')" />`).join("")}</div>
          </div>` : ""}

        ${p.tags && p.tags.length ? `
          <div style="margin:10px 0;">
            <div class="field-label">20 THẺ TAG SEO YOUTUBE:</div>
            <div class="row-flex">${p.tags.map(tg => `<span class="badge badge-tag">#${esc(tg)}</span>`).join("")}</div>
          </div>` : ""}

        ${p.scenes && p.scenes.length ? `
          <details style="margin-top:10px;">
            <summary style="cursor:pointer; font-weight:600; color:var(--accent);">🎞️ Xem & Tạo Lại Riêng Từng Cảnh (${p.scenes.length} cảnh)</summary>
            <div style="margin-top:10px; display:flex; flex-direction:column; gap:8px;">
              ${p.scenes.map(sc => `
                <div style="display:flex; gap:10px; align-items:center; padding:8px; border:1px solid var(--border); border-radius:9px;">
                  ${sc.image_path ? `<img class="thumb-mini" style="width:86px;height:50px;" src="${fileUrl(sc.image_path)}" onclick="previewMedia('IMAGE',${jsArg(sc.image_path)},${jsArg('Cảnh ' + sc.index)})" />` : ""}
                  <div style="flex:1;">
                    <div><strong>Cảnh #${sc.index}: ${esc(sc.heading || "")}</strong> <span class="muted">(${sc.duration || 0}s)</span></div>
                    <div class="muted">${esc(sc.narration)}</div>
                  </div>
                  <button class="btn btn-sm" onclick="regenerateScene('${p.id}', ${sc.index})" title="Tạo lại riêng cảnh này và tự ghép nhanh vào MP4">↻ Tạo lại cảnh</button>
                </div>`).join("")}
            </div>
          </details>` : ""}
      </div>`;
    }).join("");
  } catch (e) { console.error(e); }
}

async function regenerateScene(projectId, sceneIndex) {
  try {
    await api("/api/skill/regenerate-scene", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: projectId, scene_index: sceneIndex }),
    });
    toast(`Đang tạo lại riêng Cảnh #${sceneIndex} và ghép nhanh MP4...`);
    loadProjects();
  } catch (e) { toast("Lỗi: " + e.message); }
}

/* ---------------- CHARACTERS (@TAG) ---------------- */
async function loadCharacters() {
  try {
    const d = await api("/api/characters");
    STATE.characters = d.characters || [];
    renderCharactersGrid();

    // Populate TUT VIP tag select
    const sel = document.getElementById("tut-char-tag");
    if (sel) {
      sel.innerHTML = `<option value="">Không khoá @tag nhân vật</option>` +
        STATE.characters.map(c => `<option value="${esc(c.tag)}">${esc(c.tag)} (${esc(c.category)})</option>`).join("");
    }
  } catch (e) { console.error(e); }
}

function renderCharactersGrid() {
  const q = (document.getElementById("char-search")?.value || "").toLowerCase();
  const list = STATE.characters.filter(c =>
    (STATE.charCatFilter === "ALL" || c.category === STATE.charCatFilter) &&
    (!q || (c.name || "").toLowerCase().includes(q) || (c.tag || "").toLowerCase().includes(q) || (c.description || "").toLowerCase().includes(q))
  );
  const grid = document.getElementById("characters-grid");
  grid.innerHTML = list.length ? list.map(c => `
      <div class="card" style="background:var(--bg-input); margin:0;">
        <div class="row-flex" style="justify-content:space-between; margin-bottom:8px;">
          <span class="badge badge-tag">${esc(c.category)} · ${esc(c.tag)}</span>
          <span class="badge badge-done">Sẵn sàng 100%</span>
        </div>
        ${c.images && c.images[0] ? `<img src="${fileUrl(c.images[0])}" style="width:100%;height:120px;object-fit:cover;border-radius:8px;margin-bottom:8px;" />` : ""}
        <div style="font-weight:700; margin-bottom:4px;">${esc(c.name)}</div>
        <div class="muted" style="margin-bottom:6px;">${esc(c.description || "Không có mô tả")}</div>
        <div class="muted" style="margin-bottom:10px; font-size:11px;">🔒 Đồng nhất: ${(c.images || []).length} ảnh tham chiếu · Seed cố định</div>
        <div class="row-flex">
          <button class="btn btn-sm btn-primary" onclick="useTagIn('image',${jsArg(c.tag)})">→ Tạo Ảnh</button>
          <button class="btn btn-sm" onclick="useTagIn('video',${jsArg(c.tag)})">→ Tạo Video</button>
          <button class="btn btn-sm" onclick="openCharGallery(${jsArg(c.id)})">🖼️ Bộ ảnh</button>
          <button class="btn btn-sm btn-danger" onclick="deleteChar(${jsArg(c.id)})">Xoá</button>
        </div>
      </div>`).join("") : `<div class="muted">Không tìm thấy gói @tag nào khớp bộ lọc.</div>`;
}

function openCharGallery(charId) {
  const c = STATE.characters.find(x => x.id === charId);
  if (!c) return;
  const imgs = c.images || [];
  openModal(`
    <div class="card-header"><strong>🖼️ Bộ Ảnh Tham Chiếu — ${esc(c.tag)} (${imgs.length} ảnh)</strong><button class="btn btn-sm" onclick="closeModal()">✕</button></div>
    <p class="muted" style="margin-bottom:10px;">Mô tả khoá đồng nhất: ${esc(c.description || "Chưa có")}</p>
    ${imgs.length ? `<div class="media-grid">${imgs.map(p => `<img class="media-thumb" src="${fileUrl(p)}" onclick="previewMedia('IMAGE',${jsArg(p)},${jsArg(c.tag)})" />`).join("")}</div>`
      : `<div class="muted">Gói này chưa có ảnh tham chiếu. Bạn có thể dùng "📂 Nhập Thư Mục Tự Gom @tag" để nạp thêm ảnh cùng tên tiền tố (${esc(c.name)}_1.png, ${esc(c.name)}_2.png...).</div>`}
  `);
}

function useTagIn(view, tag) {
  switchView(view);
  const el = document.getElementById(view === "image" ? "img-prompt" : "vid-prompt");
  el.value = (el.value ? el.value + " " : "") + tag + " ";
  el.focus();
}

async function createCharacterPack() {
  const name = document.getElementById("char-name").value.trim();
  if (!name) return toast("Nhập tên nhân vật / tài sản!");
  try {
    await api("/api/characters", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        category: document.getElementById("char-cat").value,
        description: document.getElementById("char-desc").value.trim(),
        images: STATE.charUploadPaths,
      }),
    });
    document.getElementById("char-name").value = "";
    document.getElementById("char-desc").value = "";
    STATE.charUploadPaths = [];
    document.getElementById("char-upload-preview").textContent = "Chưa tải ảnh.";
    toast("Đã lưu gói @tag mới!");
    loadCharacters();
  } catch (e) { toast("Lỗi: " + e.message); }
}

async function deleteChar(id) {
  await api(`/api/characters/${id}`, { method: "DELETE" });
  loadCharacters();
}

function openTagPicker(targetTextareaId) {
  const html = `
    <div class="card-header"><strong>📦 Chọn Gói Nhân Vật / Tài Sản (@tag)</strong><button class="btn btn-sm" onclick="closeModal()">✕</button></div>
    <div class="grid-2">${STATE.characters.map(c => `
      <div class="card" style="margin:0; cursor:pointer;" onclick="insertTag('${targetTextareaId}','${esc(c.tag)}')">
        <strong>${esc(c.tag)}</strong> <span class="badge badge-tag">${esc(c.category)}</span>
        <div class="muted" style="margin-top:4px;">${esc(c.description)}</div>
      </div>`).join("")}
    </div>`;
  openModal(html);
}

function insertTag(textareaId, tag) {
  const el = document.getElementById(textareaId);
  el.value = (el.value ? el.value + " " : "") + tag + " ";
  closeModal();
  el.focus();
}

/* ---------------- ACCOUNTS (TÀI KHOẢN) ---------------- */
async function loadAccounts() {
  try {
    const d = await api("/api/accounts");
    STATE.selectedAccGroup = d.active_account_group || "ALL";
    STATE.accounts = d.accounts || [];
    STATE.accountGroups = d.groups || ["Kho Chính US", "Kho Dự Phòng"];
    STATE.proxyPool = d.proxy_pool || [];
    const poolCnt = document.getElementById("acc-proxy-pool-cnt");
    if (poolCnt) poolCnt.textContent = STATE.proxyPool.length;
    const st = d.stats || {};

    document.getElementById("acc-stat-total").textContent = `Tổng: ${st.total || 0}`;
    document.getElementById("acc-stat-live").textContent = `Đang bật LIVE: ${st.live || 0}`;
    document.getElementById("acc-stat-paused").textContent = `Đang nghỉ: ${st.paused || 0}`;
    document.getElementById("acc-stat-noproxy").textContent = `Trực tiếp: ${st.no_proxy || 0}`;
    document.getElementById("acc-stat-err").textContent = `Lỗi: ${st.errors || 0}`;
    document.getElementById("acc-stat-health").textContent = `Sức khoẻ TB: ${st.avg_health == null ? "Chưa kiểm tra" : st.avg_health + "%"}`;

    const sbAcc = document.getElementById("sb-accounts");
    if (sbAcc) sbAcc.textContent = `${st.live || 0}/${st.total || 0} LIVE`;

    // Render group filter pills
    const gbar = document.getElementById("acc-groups-bar");
    const pills = [
      `<span class="muted" style="font-weight:700;">KHO TÀI KHOẢN:</span>`,
      `<div class="pill ${STATE.selectedAccGroup === "ALL" ? "active" : ""}" onclick="selectAccGroup('ALL')">Tất cả (${st.total || 0})</div>`,
      `<div class="pill ${STATE.selectedAccGroup === "UNASSIGNED" ? "active" : ""}" onclick="selectAccGroup('UNASSIGNED')">Chưa vào kho</div>`,
      ...STATE.accountGroups.map(g =>
        `<div class="pill ${STATE.selectedAccGroup === g ? "active" : ""}" onclick="selectAccGroup(${jsArg(g)})">${esc(g)}</div>`
      ),
    ];
    gbar.innerHTML = pills.join("");

    // Render table
    const tb = document.getElementById("accounts-tbody");
    if (!STATE.accounts.length) {
      tb.innerHTML = `<tr><td colspan="8" class="muted">Chưa có tài khoản nào trong kho này. Bấm "➕ Thêm Tài Khoản / API Key" hoặc "📧 Nạp Hàng Loạt"!</td></tr>`;
      return;
    }
    tb.innerHTML = STATE.accounts.map((a, idx) => {
      const h = Number(a.health ?? 100);
      const hColor = h >= 80 ? "#10b981" : (h >= 40 ? "#f59e0b" : "#ef4444");
      const isMuseWeb = a.provider === "Muse Web";
      const stBadge = isMuseWeb && a.enabled
        ? `<span class="badge badge-queue">${a.profile_initialized ? "Phiên cần xác minh" : "Chưa mở hồ sơ"}</span>`
        : a.status === "LIVE" && a.enabled
        ? `<span class="badge badge-done">LIVE</span>`
        : (a.status === "ERROR" ? `<span class="badge badge-err">LỖI</span>` : `<span class="badge badge-queue">NGHỈ</span>`);
      const maskedKey = a.api_key ? (a.api_key.slice(0, 6) + "••••" + a.api_key.slice(-4)) : "Không cần Key";
      const isPrimary = d.primary_account_id === a.id;
      return `<tr>
        <td>${idx + 1}</td>
        <td><strong>${esc(a.name)}</strong> ${isPrimary ? `<span class="badge badge-done">★ Chính</span>` : ""}<div class="muted">${esc(a.group || "Chưa phân nhóm")}${a.single_use ? " · 1-lần" : ""}</div></td>
        <td>${stBadge}</td>
        <td><div><span class="badge badge-tag">${esc(a.provider)}</span></div><div class="muted">${esc(a.uid || maskedKey)}</div></td>
        <td class="muted">
          <div>${esc(a.proxy || "Trực tiếp")}</div>
          ${a.proxy_bound_count > 0
            ? `<span class="badge ${a.proxy_overloaded ? "badge-err" : (a.proxy_bound_count >= a.proxy_max ? "badge-queue" : "badge-done")}" title="Các nick đang dùng chung Proxy này: ${esc((a.proxy_bound_names || []).join(', '))}">${a.proxy_bound_count}/${a.proxy_max} nick${a.proxy_overloaded ? " · Quá tải!" : ""}</span>`
            : `<span class="muted" style="font-size:11px;">Chưa gắn Proxy riêng</span>`}
        </td>
        <td><strong>${a.used_count || 0}</strong> / ${a.daily_limit || 100}<div class="muted">${esc(a.note || "")}</div></td>
        <td style="min-width:110px;">
          <div class="row-flex" style="gap:6px;">
            <div style="flex:1;height:6px;background:rgba(148,163,184,0.2);border-radius:99px;overflow:hidden;">
              <div style="width:${h}%;height:100%;background:${hColor};"></div>
            </div>
            <span class="muted">${h}%</span>
          </div>
        </td>
        <td>
          <div class="row-flex">
            <button class="btn btn-sm" title="Mở cửa sổ trình duyệt phân vùng riêng để đăng nhập thủ công cho tài khoản này" onclick="openAccountWeb(${jsArg(a.id)})">🌐 Web</button>
            ${isMuseWeb && (a.uid || a.name || "").includes("@") ? `<button class="btn btn-sm" onclick="openMuseWithEmail(${jsArg(a.id)}, ${jsArg(a.uid || a.name)})">Web + sao chép email</button>` : ""}
            ${isMuseWeb ? `<button class="btn btn-sm" onclick="openMuseWebmail(${jsArg(a.id)})">Mở hộp thư</button>` : ""}
            <button class="btn btn-sm" title="Đặt làm Tài khoản Chính (★)" onclick="setPrimaryAccount(${jsArg(a.id)})">${isPrimary ? "★" : "☆"}</button>
            <button class="btn btn-sm" title="Đổi sang Proxy trống khác trong Kho Proxy (đưa Proxy cũ vào Cooldown 60s)" onclick="swapAccountProxy(${jsArg(a.id)})">🔄</button>
            <button class="btn btn-sm" title="Sửa Key / Proxy / Hạn mức" onclick="openEditAccountModal(${jsArg(a.id)})">✏️</button>
            <button class="btn btn-sm" title="Reset lượt dùng về 0" onclick="resetAccountQuota(${jsArg(a.id)})">↺</button>
            <button class="btn btn-sm" title="Kiểm tra kết nối LIVE thật" onclick="checkAccount(${jsArg(a.id)})">✓</button>
            <button class="btn btn-sm ${a.enabled ? "btn-primary" : ""}" onclick="toggleAccount(${jsArg(a.id)})">${a.enabled ? "Bật" : "Tắt"}</button>
            <button class="btn btn-sm btn-danger" onclick="deleteAccount(${jsArg(a.id)})">✕</button>
          </div>
        </td>
      </tr>`;
    }).join("");
  } catch (e) { toast("Không tải được kho tài khoản: " + e.message); }
}

async function selectAccGroup(g) {
  try {
    await api("/api/accounts/active-group", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group: g }),
    });
    STATE.selectedAccGroup = g;
    await loadAccounts();
  } catch (error) { toast(error.message); }
}

async function addMuseWebAccount() {
  const nickname = window.prompt("Tên hồ sơ Muse");
  if (!nickname?.trim()) return;
  try {
    const group = STATE.selectedAccGroup === "ALL" ? (STATE.accountGroups[0] || "Kho Chính") : STATE.selectedAccGroup;
    const result = await api("/api/accounts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: nickname.trim(), provider: "Muse Web", group }),
    });
    await loadAccounts();
    await openAccountWeb(result.account.id);
  } catch (error) {
    toast(error.message);
  }
}

function openOfficialLoginModal() {
  const portals = [
    { name: "OpenRouter (Muse Spark · Seedream 4.0 · Seedance 2.0)", provider: "Muse AI", url: "https://openrouter.ai/keys", badge: "Khuyên dùng" },
    { name: "Google AI Studio (Gemini 2.0 Flash · Imagen · Khoá @tag)", provider: "Gemini API", url: "https://aistudio.google.com/apikey", badge: "Có gói Free" },
    { name: "Meta Developer / Model API (Muse Spark chính thức)", provider: "Muse AI", url: "https://llama.developer.meta.com/", badge: "Meta API" },
    { name: "OpenAI Platform (GPT-4o-mini · DALL-E 3)", provider: "OpenAI API", url: "https://platform.openai.com/api-keys", badge: "OpenAI" },
    { name: "Fal.ai Dashboard (Video & Ảnh AI chính thức)", provider: "Muse AI", url: "https://fal.ai/dashboard/keys", badge: "Fal.ai" },
  ];
  const opts = STATE.accountGroups.map(g => `<option value="${esc(g)}">${esc(g)}</option>`).join("");
  openModal(`
    <div class="card-header"><strong>🌐 Đăng Nhập Cổng Chính Thức & Dán API Key</strong><button class="btn btn-sm" onclick="closeModal()">✕</button></div>
    <p class="muted" style="margin-bottom:10px;">Bước 1: Bấm mở cổng bạn muốn đăng nhập để tạo API Key chính thức. Bước 2: Dán Key vào ô bên dưới rồi bấm <strong>Lưu & Kiểm Tra LIVE</strong>.</p>
    <div style="display:flex; flex-direction:column; gap:7px; margin-bottom:14px;">
      ${portals.map(p => `
        <div class="row-flex" style="justify-content:space-between; padding:8px 10px; background:var(--bg-input); border:1px solid var(--border); border-radius:9px;">
          <div><strong>${esc(p.name)}</strong> <span class="badge badge-tag">${esc(p.badge)}</span></div>
          <button class="btn btn-sm btn-primary" onclick="window.open(${jsArg(p.url)},'_blank'); document.getElementById('q-acc-provider').value=${jsArg(p.provider)};">🌐 Mở Trang Đăng Nhập</button>
        </div>`).join("")}
    </div>
    <div class="grid-3" style="gap:8px; margin-bottom:10px;">
      <div><label class="field-label">TÊN TÀI KHOẢN</label><input type="text" id="q-acc-name" placeholder="vd: muse_key_01" /></div>
      <div>
        <label class="field-label">NHÀ CUNG CẤP</label>
        <select id="q-acc-provider">
          <option value="Muse AI">Muse AI (OpenRouter / Meta)</option>
          <option value="Gemini API">Gemini API (Google AI Studio)</option>
          <option value="OpenAI API">OpenAI API</option>
          <option value="Anthropic Claude">Anthropic Claude</option>
        </select>
      </div>
      <div><label class="field-label">KHO LƯU</label><select id="q-acc-group">${opts}</select></div>
    </div>
    <label class="field-label">DÁN API KEY CHÍNH THỨC VỪA LẤY</label>
    <input type="password" id="q-acc-key" placeholder="sk-or-... / AIza... / sk-..." style="margin-bottom:12px;" />
    <div style="display:flex; justify-content:flex-end; gap:8px;">
      <button class="btn" onclick="closeModal()">Đóng</button>
      <button class="btn btn-success" onclick="submitQuickOfficialKey()">💾 Lưu & Kiểm Tra LIVE Ngay</button>
    </div>
  `);
}

async function submitQuickOfficialKey() {
  const api_key = document.getElementById("q-acc-key")?.value.trim();
  if (!api_key) return toast("Vui lòng dán API Key vừa lấy!");
  const provider = document.getElementById("q-acc-provider")?.value || "Muse AI";
  const name = document.getElementById("q-acc-name")?.value.trim() || `${provider.toLowerCase().replace(/\s+/g, "_")}_${Date.now().toString().slice(-4)}`;
  const group = document.getElementById("q-acc-group")?.value || "Kho Chính US";
  try {
    const res = await api("/api/accounts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, group, provider, api_key, proxy: "Trực tiếp", daily_limit: 200 }),
    });
    const aid = res.account?.id;
    closeModal();
    toast("⏳ Đã lưu Key! Đang kiểm tra kết nối LIVE...");
    if (aid) await api(`/api/accounts/${aid}/check`, { method: "POST" });
    await loadAccounts();
    toast("✓ Đã thêm & kiểm tra tài khoản xong!");
  } catch (e) { toast("Lỗi: " + e.message); }
}

function openAddAccountModal() {
  const opts = STATE.accountGroups.map(g => `<option value="${esc(g)}">${esc(g)}</option>`).join("");
  openModal(`
    <div class="card-header"><strong>➕ Thêm Tài Khoản / API Key Mới</strong><button class="btn btn-sm" onclick="closeModal()">✕</button></div>
    <div class="grid-2" style="gap:10px; margin-bottom:10px;">
      <div><label class="field-label">TÊN GỢI NHỚ</label><input type="text" id="m-acc-name" placeholder="vd: gemini_chinh_01" /></div>
      <div><label class="field-label">KHO / NHÓM</label><select id="m-acc-group">${opts}</select></div>
      <div>
        <label class="field-label">NHÀ CUNG CẤP (PROVIDER)</label>
        <select id="m-acc-provider">
          <option value="Gemini API">Gemini API (LLM + Imagen 3)</option>
          <option value="OpenAI API">OpenAI API (GPT + DALL-E 3)</option>
          <option value="Anthropic Claude">Anthropic Claude API</option>
          <option value="ElevenLabs">ElevenLabs TTS</option>
          <option value="Pexels / Pixabay">Pexels / Pixabay Stock</option>
          <option value="Muse AI">Muse AI Profile</option>
        </select>
      </div>
      <div><label class="field-label">EMAIL / UID</label><input type="text" id="m-acc-uid" placeholder="email@domain.com" /></div>
      <div><label class="field-label">API KEY / TOKEN</label><input type="password" id="m-acc-key" placeholder="AIza... / sk-..." /></div>
      <div><label class="field-label">PROXY (TUỲ CHỌN)</label><input type="text" id="m-acc-proxy" placeholder="Trực tiếp hoặc ip:port:user:pass" value="Trực tiếp" /></div>
      <div><label class="field-label">HẠN MỨC LƯỢT / NGÀY</label><input type="number" id="m-acc-limit" value="100" min="1" /></div>
      <div style="display:flex; align-items:flex-end; padding-bottom:6px;">
        <label class="row-flex" style="cursor:pointer;"><input type="checkbox" id="m-acc-single" /> <span class="muted">Tự tắt nghỉ khi hết hạn mức</span></label>
      </div>
    </div>
    <div style="display:flex; justify-content:flex-end; gap:8px;">
      <button class="btn" onclick="closeModal()">Huỷ</button>
      <button class="btn btn-primary" onclick="submitNewAccount()">💾 Lưu Tài Khoản</button>
    </div>
  `);
}

async function submitNewAccount() {
  const name = document.getElementById("m-acc-name").value.trim() || "tai_khoan_moi";
  try {
    await api("/api/accounts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        group: document.getElementById("m-acc-group").value,
        provider: document.getElementById("m-acc-provider").value,
        uid: document.getElementById("m-acc-uid").value.trim(),
        api_key: document.getElementById("m-acc-key").value.trim(),
        proxy: document.getElementById("m-acc-proxy").value.trim() || "Trực tiếp",
        daily_limit: Number(document.getElementById("m-acc-limit").value || 100),
        single_use: document.getElementById("m-acc-single").checked,
      }),
    });
    closeModal();
    toast("✓ Đã thêm tài khoản vào kho xoay!");
    loadAccounts();
  } catch (e) { toast("Lỗi: " + e.message); }
}

function openMuseEmailBatch() {
  const groupOptions = STATE.accountGroups.map(group =>
    `<option value="${esc(group)}" ${group === STATE.selectedAccGroup ? "selected" : ""}>${esc(group)}</option>`
  ).join("");
  openModal(`
    <div class="card-header"><strong>Thêm email Muse hàng loạt</strong><button class="btn btn-sm" onclick="closeModal()">×</button></div>
    <label class="field-label" for="muse-batch-group">Kho tài khoản</label>
    <select id="muse-batch-group">${groupOptions}</select>
    <label class="field-label" for="muse-batch-emails">Mỗi dòng: email, email|mật_khẩu hoặc email|link_hộp_thư_OTP. Tối đa 200 email.</label>
    <textarea id="muse-batch-emails" rows="8" placeholder="ten@example.com"></textarea>
    <p class="muted">Ứng dụng chỉ dùng phần email để tạo hồ sơ. Mật khẩu và link hộp thư được bỏ qua. Bấm Web ở từng dòng để tự đăng nhập và xác minh trong trình duyệt.</p>
    <button class="btn btn-primary" onclick="submitMuseEmailBatch(this)">Thêm hồ sơ</button>
  `);
}

async function submitMuseEmailBatch(button) {
  const field = document.getElementById("muse-batch-emails");
  const emails = field.value.split(/\r?\n/).map((line) => line.split("|", 1)[0].trim()).filter(Boolean);
  const group = document.getElementById("muse-batch-group").value || "Kho Chính";
  button.disabled = true;
  try {
    const result = await api("/api/accounts/muse-web/bulk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ emails, group }),
    });
    field.value = "";
    closeModal();
    await loadAccounts();
    toast(`Đã thêm ${result.created} hồ sơ. Trùng ${result.duplicates} email.`);
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
}

function openBulkAccountModal() {
  const opts = STATE.accountGroups.map(g => `<option value="${esc(g)}">${esc(g)}</option>`).join("");
  openModal(`
    <div class="card-header"><strong>📧 Nạp Hàng Loạt Tài Khoản / API Key</strong><button class="btn btn-sm" onclick="closeModal()">✕</button></div>
    <div class="grid-2" style="gap:10px; margin-bottom:10px;">
      <div><label class="field-label">KHO ĐÍCH</label><select id="b-acc-group">${opts}</select></div>
      <div>
        <label class="field-label">NHÀ CUNG CẤP</label>
        <select id="b-acc-provider">
          <option value="Gemini API">Gemini API</option>
          <option value="OpenAI API">OpenAI API</option>
          <option value="Anthropic Claude">Anthropic Claude</option>
          <option value="Muse AI">Muse AI Profile</option>
        </select>
      </div>
    </div>
    <label class="field-label">DÁN DANH SÁCH (MỖI DÒNG 1 TÀI KHOẢN: email_hoac_ten|api_key|proxy_tuy_chon)</label>
    <textarea id="b-acc-lines" style="min-height:130px;" placeholder="acc1@gmail.com|AIzaSyXXXX|Trực tiếp&#10;acc2@gmail.com|AIzaSyYYYY|104.28.15.10:8080:user:pass"></textarea>
    <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:12px;">
      <button class="btn" onclick="closeModal()">Huỷ</button>
      <button class="btn btn-primary" onclick="submitBulkAccounts()">⚡ Nạp Hàng Loạt</button>
    </div>
  `);
}

async function submitBulkAccounts() {
  const lines = document.getElementById("b-acc-lines").value.trim();
  if (!lines) return toast("Vui lòng dán danh sách tài khoản!");
  try {
    const res = await api("/api/accounts/bulk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        lines,
        group: document.getElementById("b-acc-group").value,
        provider: document.getElementById("b-acc-provider").value,
      }),
    });
    closeModal();
    toast(`✓ Đã nạp thành công ${res.added} tài khoản!`);
    loadAccounts();
  } catch (e) { toast("Lỗi: " + e.message); }
}

async function addAccountGroupPrompt() {
  const name = prompt("Nhập tên Kho tài khoản mới (vd: Kho Chính US, Kho Dự Phòng 2):");
  if (!name || !name.trim()) return;
  await api("/api/accounts/groups", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: name.trim() }),
  });
  toast("Đã tạo kho mới: " + name.trim());
  loadAccounts();
}

async function toggleAccount(id) {
  await api(`/api/accounts/${id}/toggle`, { method: "POST" });
  loadAccounts();
}

async function setPrimaryAccount(id) {
  await api(`/api/accounts/${id}/primary`, { method: "POST" });
  toast("★ Đã đặt làm Tài khoản Chính!");
  loadAccounts();
}

async function openMuseWithEmail(id, email) {
  try {
    await navigator.clipboard.writeText(email.split("|", 1)[0].trim());
    if (await openAccountWeb(id)) toast("Đã sao chép email. Nhấn Ctrl+V trong ô đăng nhập Muse.");
  } catch {
    toast("Không sao chép được email. Bạn có thể sao chép từ dòng tài khoản.");
  }
}

async function openMuseWebmail(id) {
  const key = `muse-webmail-login:${id}`;
  const saved = localStorage.getItem(key);
  if (saved) {
    await openAccountWeb(id, { webmail: saved });
    return;
  }
  const address = window.prompt("Nhập trang đăng nhập webmail HTTPS hoặc lưu trong Sửa tài khoản: email | địa chỉ webmail.", "");
  if (!address?.trim()) return;
  if (await openAccountWeb(id, { webmail: address.trim() })) localStorage.setItem(key, address.trim());
}

async function openAccountWeb(id, options = {}) {
  try {
    const account = STATE.accounts.find(item => item.id === id);
    if (!options.webmail && account?.provider === "Muse Web") {
      const webmail = localStorage.getItem(`muse-webmail-login:${id}`);
      if (webmail) options = { ...options, companion_webmail: webmail };
    }
    const r = await api(`/api/accounts/${id}/open-web`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(options),
    });
    if (r.url === "https://muse.ai/") {
      toast(r.proxy_auth ? "Nhập user và pass của proxy trong hộp xác thực của trình duyệt." : "Đã mở Muse Web. Nếu vừa đổi proxy, hãy đóng cửa sổ hồ sơ này rồi mở lại.");
      await loadAccounts();
    } else {
      toast(`🌐 Đã mở cửa sổ trình duyệt phân vùng riêng tới ${r.url}`);
    }
    return true;
  } catch (e) {
    toast("Lỗi mở trình duyệt: " + e.message);
    return false;
  }
}

async function resetAccountQuota(id) {
  await api(`/api/accounts/${id}/reset`, { method: "POST" });
  toast("↺ Đã reset lượt dùng về 0 và bật lại LIVE!");
  loadAccounts();
}

async function swapAccountProxy(id) {
  try {
    const r = await api(`/api/accounts/${id}/swap-proxy`, { method: "POST" });
    toast(`🔄 Đã đổi Proxy thành công → ${r.new_proxy}`);
    loadAccounts();
  } catch (e) { toast("Lỗi đổi Proxy: " + e.message); }
}

async function autoAssignProxies() {
  try {
    const r = await api("/api/proxies/auto-assign", { method: "POST" });
    toast(`⚡ Đã tự gắn Proxy cho ${r.assigned} tài khoản (tối đa 2 nick/proxy)!`);
    loadAccounts();
  } catch (e) { toast("Lỗi: " + e.message); }
}

function openProxyPoolModal() {
  const pool = STATE.proxyPool || [];
  openModal(`
    <div class="card-header"><strong>🌐 Kho Proxy & Bản Đồ Gắn Nick (Tối đa 2 Nick / 1 Proxy)</strong><button class="btn btn-sm" onclick="closeModal()">✕</button></div>
    <p class="muted" style="margin-bottom:10px;">
      • <strong>Khi nào đổi Proxy:</strong> Tự đưa vào Cooldown 60s khi gặp lỗi mạng / 403 / 429 hoặc khi bạn bấm nút 🔄 trên tài khoản.<br/>
      • <strong>Khi nào được dùng lại:</strong> Sau khi hết thời gian Cooldown (0s) và số nick đang gắn &lt; 2 nick/proxy (hoặc khi nick cũ giải phóng slot).
    </p>
    <div style="margin-bottom:12px;">
      <label class="field-label">NẠP THÊM PROXY VÀO KHO (MỖI DÒNG 1 PROXY: ip:port:user:pass hoặc socks5://...)</label>
      <textarea id="m-proxy-lines" style="min-height:72px;" placeholder="89.106.0.158:23909:user:pass&#10;socks5://45.155.203.150:1080:user:pass"></textarea>
      <div class="row-flex" style="justify-content:flex-end; margin-top:6px;">
        <button class="btn btn-sm btn-primary" onclick="submitBulkProxies()">+ Nạp Vào Kho Proxy</button>
      </div>
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Proxy</th><th>Trạng thái</th><th>Nick đang gắn</th><th>Cooldown</th><th>Xoá</th></tr></thead>
        <tbody>
          ${pool.length ? pool.map(p => `<tr>
            <td style="font-size:12px; font-family:Consolas;">${esc(p.proxy)}</td>
            <td><span class="badge ${p.status === "LIVE" ? "badge-done" : (p.status === "COOLDOWN" ? "badge-queue" : "badge-err")}">${esc(p.status)}</span></td>
            <td><strong>${(p.bound_accounts || []).length}/${p.max_accounts || 2}</strong> <span class="muted">${esc((p.bound_accounts || []).join(", ") || "Đang trống")}</span></td>
            <td class="muted">${p.cooldown_left_sec > 0 ? p.cooldown_left_sec + "s (Chờ)" : "Sẵn sàng dùng lại"}</td>
            <td><button class="btn btn-sm btn-danger" onclick="deletePoolProxy(${jsArg(p.id)})">✕</button></td>
          </tr>`).join("") : `<tr><td colspan="5" class="muted">Kho Proxy đang trống. Dán danh sách Proxy ở trên để nạp vào kho!</td></tr>`}
        </tbody>
      </table>
    </div>
  `);
}

async function submitBulkProxies() {
  const lines = document.getElementById("m-proxy-lines")?.value.trim();
  if (!lines) return toast("Dán ít nhất 1 Proxy!");
  const r = await api("/api/proxies/bulk", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lines }) });
  toast(`✓ Đã nạp ${r.added} Proxy vào Kho!`);
  await loadAccounts();
  openProxyPoolModal();
}

async function deletePoolProxy(id) {
  await api(`/api/proxies/${id}`, { method: "DELETE" });
  await loadAccounts();
  openProxyPoolModal();
}

function openEditAccountModal(id) {
  const a = STATE.accounts.find(x => x.id === id);
  if (!a) return;
  const opts = STATE.accountGroups.map(g => `<option value="${esc(g)}" ${g === a.group ? "selected" : ""}>${esc(g)}</option>`).join("");
  const provs = [...new Set([a.provider, "Muse Web", "Muse AI", "Gemini API", "OpenAI API", "Anthropic Claude", "ElevenLabs", "Pollinations / Edge-TTS"].filter(Boolean))];
  const pOpts = provs.map(p => `<option value="${esc(p)}" ${p === a.provider ? "selected" : ""}>${esc(p)}</option>`).join("");
  openModal(`
    <div class="card-header"><strong>✏️ Sửa Tài Khoản: ${esc(a.name)}</strong><button class="btn btn-sm" onclick="closeModal()">✕</button></div>
    <div class="grid-2" style="gap:10px; margin-bottom:10px;">
      <div><label class="field-label">TÊN GỢI NHỚ</label><input type="text" id="m-acc-name" value="${esc(a.name)}" /></div>
      <div><label class="field-label">KHO / NHÓM</label><select id="m-acc-group">${opts}</select></div>
      <div><label class="field-label">NHÀ CUNG CẤP</label><select id="m-acc-provider">${pOpts}</select></div>
      <div><label class="field-label">EMAIL / UID</label><input type="text" id="m-acc-uid" value="${esc([a.uid, a.provider === "Muse Web" ? localStorage.getItem(`muse-webmail-login:${id}`) : null].filter(Boolean).join(" | "))}" /></div>
      <div><label class="field-label">API KEY MỚI (ĐỂ TRỐNG = GIỮ KEY CŨ)</label><input type="password" id="m-acc-key" placeholder="Nhập Key mới nếu muốn thay..." /></div>
      <div><label class="field-label">PROXY RIÊNG</label><input type="text" id="m-acc-proxy" value="${esc(a.proxy || "Trực tiếp")}" /></div>
      <div><label class="field-label">HẠN MỨC / NGÀY</label><input type="number" id="m-acc-limit" value="${a.daily_limit || 100}" min="1" /></div>
      <div style="display:flex; align-items:flex-end; padding-bottom:6px;">
        <label class="row-flex" style="cursor:pointer;"><input type="checkbox" id="m-acc-single" ${a.single_use ? "checked" : ""} /> <span class="muted">Tự tắt khi hết lượt</span></label>
      </div>
    </div>
    <div style="display:flex; justify-content:flex-end; gap:8px;">
      <button class="btn" onclick="closeModal()">Huỷ</button>
      <button class="btn btn-primary" onclick="submitEditAccount(${jsArg(a.id)})">💾 Cập Nhật</button>
    </div>
  `);
}

async function submitEditAccount(id) {
  const provider = document.getElementById("m-acc-provider").value;
  const rawUid = document.getElementById("m-acc-uid").value.trim();
  const [email, rawWebmail] = provider === "Muse Web" ? rawUid.split("|", 2).map(part => part.trim()) : [rawUid];
  let webmail = null;
  if (rawWebmail) {
    try {
      const address = new URL(rawWebmail);
      if (address.protocol !== "https:" || address.username || address.password || address.search || address.hash) {
        throw new Error();
      }
      webmail = address.href;
    } catch {
      toast("Link hộp thư chưa được lưu. Dùng địa chỉ HTTPS của trang đăng nhập, không kèm mã hoặc khóa.");
    }
  }
  try {
    await api(`/api/accounts/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: document.getElementById("m-acc-name").value.trim(),
        group: document.getElementById("m-acc-group").value,
        provider: document.getElementById("m-acc-provider").value,
        uid: email,
        api_key: document.getElementById("m-acc-key").value.trim(),
        proxy: document.getElementById("m-acc-proxy").value.trim() || "Trực tiếp",
        daily_limit: Number(document.getElementById("m-acc-limit").value || 100),
        single_use: document.getElementById("m-acc-single").checked,
      }),
    });
    if (webmail) localStorage.setItem(`muse-webmail-login:${id}`, webmail);
    closeModal();
    toast("✓ Đã cập nhật thông tin tài khoản!");
    loadAccounts();
  } catch (e) { toast("Lỗi: " + e.message); }
}

async function checkAccount(id) {
  toast("Đang kiểm tra trạng thái LIVE...");
  await api(`/api/accounts/${id}/check`, { method: "POST" });
  loadAccounts();
}

async function checkAllAccounts() {
  toast("Đang kiểm tra LIVE toàn bộ tài khoản...");
  await api("/api/accounts/check-all", { method: "POST" });
  toast("✓ Đã kiểm tra xong!");
  loadAccounts();
}

async function deleteAccount(id) {
  await api(`/api/accounts/${id}`, { method: "DELETE" });
  loadAccounts();
}

function exportAccountsJson() {
  const blob = new Blob([JSON.stringify({ accounts: STATE.accounts }, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "muse_studio_accounts.json";
  a.click();
  toast("Đã xuất file JSON tài khoản!");
}

/* ---------------- MEDIA LIBRARY ---------------- */
async function loadLibrary() {
  try {
    const d = await api("/api/media/library");
    const all = d.items || [];
    const tools = d.media_tools || [];
    const setT = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    setT("lib-kpi-total", all.length);
    setT("lib-kpi-video", all.filter(x => x.type === "VIDEO").length);
    setT("lib-kpi-image", all.filter(x => x.type === "IMAGE").length);
    setT("lib-kpi-tools", tools.length);

    const q = (document.getElementById("lib-search")?.value || "").toLowerCase();
    const sort = document.getElementById("lib-sort")?.value || "newest";
    let items = all.filter(x =>
      (STATE.libFilter === "ALL" || x.type === STATE.libFilter) &&
      (!q || (x.prompt || "").toLowerCase().includes(q) || (x.filename || "").toLowerCase().includes(q))
    );
    items.sort((a, b) => sort === "oldest"
      ? String(a.created_at).localeCompare(String(b.created_at))
      : String(b.created_at).localeCompare(String(a.created_at))
    );
    const grid = document.getElementById("library-grid");
    grid.innerHTML = items.length ? items.map(it => `
      <div class="media-card">
        ${it.thumbnail ? `<img class="media-thumb" src="${fileUrl(it.thumbnail)}" onclick="previewMedia(${jsArg(it.type)},${jsArg(it.path)},${jsArg(it.prompt)})" />`
          : `<div class="media-thumb" style="display:flex;align-items:center;justify-content:center;color:#94a3b8;" onclick="previewMedia(${jsArg(it.type)},${jsArg(it.path)},${jsArg(it.prompt)})">🎬 VIDEO</div>`}
        <div class="media-body">
          <div class="row-flex" style="justify-content:space-between;">
            <span class="badge badge-tag">${it.type}</span>
            <span class="muted">${esc(it.aspect)}</span>
          </div>
          <div class="media-prompt">${esc(it.prompt)}</div>
          <div class="row-flex" style="margin-top:auto;">
            <button class="btn btn-sm btn-primary" onclick="previewMedia(${jsArg(it.type)},${jsArg(it.path)},${jsArg(it.prompt)})">Xem</button>
            <button class="btn btn-sm" onclick="openExplorer(${jsArg(it.path)})">📂</button>
          </div>
        </div>
      </div>`).join("") : `<div class="muted">Kho Media đang trống.</div>`;
  } catch (e) { console.error(e); }
}

/* ---------------- AUDIO & MERGER ---------------- */
let mergeQueue = [];
function renderMergeQueue() {
  const el = document.getElementById("merge-list");
  if (!mergeQueue.length) {
    el.innerHTML = `<div class="muted">Chưa có clip nào trong danh sách ghép.</div>`;
    return;
  }
  el.innerHTML = mergeQueue.map((p, i) => `
    <div class="row-flex" style="justify-content:space-between; padding:6px 8px; border-bottom:1px solid var(--border);">
      <span style="font-size:12px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:75%;">#${i + 1} · ${esc(p.split(/[\\/]/).pop())}</span>
      <div class="row-flex">
        <button class="btn btn-sm" onclick="moveMergeItem(${i},-1)">↑</button>
        <button class="btn btn-sm" onclick="moveMergeItem(${i},1)">↓</button>
        <button class="btn btn-sm btn-danger" onclick="mergeQueue.splice(${i},1); renderMergeQueue();">✕</button>
      </div>
    </div>`).join("");
}

function moveMergeItem(i, dir) {
  const j = i + dir;
  if (j < 0 || j >= mergeQueue.length) return;
  [mergeQueue[i], mergeQueue[j]] = [mergeQueue[j], mergeQueue[i]];
  renderMergeQueue();
}

function addPathToMerger(path) {
  mergeQueue.push(path);
  renderMergeQueue();
  switchView("audio");
  toast("Đã thêm clip vào bàn ghép FFmpeg!");
}

async function loadRecentVideosToMerger() {
  const d = await api("/api/media/library");
  const vids = (d.items || []).filter(x => x.type === "VIDEO").map(x => x.path);
  if (!vids.length) return toast("Chưa có video nào vừa tạo.");
  mergeQueue = [...mergeQueue, ...vids];
  renderMergeQueue();
  toast(`Đã nạp ${vids.length} video vào danh sách ghép!`);
}

async function sendDoneVideosToMerger() {
  await loadRecentVideosToMerger();
  switchView("audio");
}

async function runMergeVideos() {
  if (mergeQueue.length < 1) return toast("Cần ít nhất 1 video để ghép/chuẩn hoá!");
  const btn = document.getElementById("btn-run-merge");
  btn.disabled = true;
  btn.textContent = "⏳ Đang ghép & chuẩn hoá -14 LUFS...";
  try {
    const res = await api("/api/media/merge", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        video_paths: mergeQueue,
        output_name: document.getElementById("merge-out-name").value,
        aspect: document.getElementById("merge-aspect").value,
        normalize_lufs: true,
        bgm_path: STATE.mergeBgmPath || null,
      }),
    });
    toast("✓ Ghép phim hoàn tất: " + res.record.label);
    loadMediaToolsHistory();
  } catch (e) { toast("Lỗi ghép video: " + e.message); }
  btn.disabled = false;
  btn.textContent = "⚡ Thực Hiện Ghép Clip Ngay";
}

async function runAudioProcess() {
  const inp = document.getElementById("audio-input-path").value.trim();
  if (!inp) return toast("Vui lòng chọn tệp video/audio gốc!");
  const btn = document.getElementById("btn-run-audio");
  btn.disabled = true;
  btn.textContent = "⏳ Đang xử lý âm thanh...";
  try {
    const res = await api("/api/media/audio", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        input_path: inp,
        action: document.getElementById("audio-action").value,
        bgm_path: STATE.audioBgmPath || null,
        bgm_volume: Number(document.getElementById("audio-bgm-vol").value || 0.18),
        trim_silence: document.getElementById("audio-trim-silence").checked,
      }),
    });
    toast("✓ Xử lý âm thanh xong: " + res.record.label);
    loadMediaToolsHistory();
  } catch (e) { toast("Lỗi xử lý âm thanh: " + e.message); }
  btn.disabled = false;
  btn.textContent = "🎧 Chạy Xử Lý Âm Thanh";
}

async function loadMediaToolsHistory() {
  try {
    const d = await api("/api/media/library");
    const list = d.media_tools || [];
    const box = document.getElementById("media-tools-history");
    box.innerHTML = list.length ? list.map(r => `
      <div class="row-flex" style="justify-content:space-between; padding:8px 0; border-bottom:1px solid var(--border);">
        <div><strong>${esc(r.label)}</strong> <span class="muted">(${r.duration || 0}s)</span><div class="muted">${esc(r.output_path)}</div></div>
        <div class="row-flex">
          <button class="btn btn-sm btn-primary" onclick="previewMedia(${jsArg(r.output_path.endsWith(".mp4") ? "VIDEO" : "AUDIO")},${jsArg(r.output_path)},${jsArg(r.label)})">▶ Phát</button>
          <button class="btn btn-sm" onclick="openExplorer(${jsArg(r.output_path)})">📂 Mở vị trí</button>
        </div>
      </div>`).join("") : `<div class="muted">Chưa có tệp nào được xử lý.</div>`;
  } catch (e) { console.error(e); }
}

/* ---------------- LOGS & SETTINGS ---------------- */
async function loadLogs() {
  const d = await api("/api/logs");
  document.getElementById("logs-tbody").innerHTML = (d.logs || []).map(l => `
    <tr>
      <td class="muted">${esc(l.time)}</td>
      <td><span class="badge ${l.level === "ERROR" ? "badge-err" : (l.level === "WARN" ? "badge-queue" : "badge-done")}">${esc(l.level)}</span></td>
      <td><strong>${esc(l.module)}</strong></td>
      <td>${esc(l.message)}</td>
    </tr>`).join("") || `<tr><td colspan="4" class="muted">Chưa có nhật ký.</td></tr>`;
}

async function clearLogs() {
  await api("/api/logs", { method: "DELETE" });
  loadLogs();
}

async function loadSettings() {
  const d = await api("/api/settings");
  STATE.settings = d.settings || {};
  STATE.mcpConfig = d.mcp_config || {};
  applyTheme(STATE.settings.theme || "ocean-slate", STATE.settings.accent || "apple-blue");
  setPillVal("theme-pills", STATE.settings.theme || "ocean-slate");
  setPillVal("accent-pills", STATE.settings.accent || "apple-blue");
  const petIcon = STATE.settings.pet_icon || "🐱";
  setPillVal("pet-pills", petIcon);
  document.getElementById("pet-fab").textContent = petIcon;
  document.getElementById("pet-header-icon").textContent = petIcon;
  if (document.getElementById("set-muse-url")) document.getElementById("set-muse-url").value = STATE.settings.muse_api_base_url || "https://openrouter.ai/api/v1";
  if (document.getElementById("set-muse-key")) document.getElementById("set-muse-key").value = STATE.settings.muse_api_key || "";
  document.getElementById("set-gemini").value = STATE.settings.gemini_api_key || "";
  document.getElementById("set-openai").value = STATE.settings.openai_api_key || "";
  document.getElementById("set-anthropic").value = STATE.settings.anthropic_api_key || "";
  document.getElementById("set-ollama").value = STATE.settings.ollama_url || "http://127.0.0.1:11434";
  document.getElementById("set-output-dir").value = STATE.settings.output_dir || "";
  document.getElementById("set-fname-tpl").value = STATE.settings.filename_template || "{ngay}_{stt}_{loai}_{prompt}";
  if (document.getElementById("set-proxy")) document.getElementById("set-proxy").value = STATE.settings.proxy || "";
  setPillVal("proxy-proto-pills", STATE.settings.proxy_protocol || "auto");
  updateProxyBadge(STATE.settings.proxy || "", STATE.settings.proxy_protocol || "auto");
  if (STATE.settings.proxy_last_ip && document.getElementById("ip-check-result")) {
    document.getElementById("ip-check-result").textContent =
      `Lần kiểm tra gần nhất (${STATE.settings.proxy_last_checked || ""}): IP ${STATE.settings.proxy_last_ip} · ${STATE.settings.proxy_last_country || ""} · ${STATE.settings.proxy_last_isp || ""}`;
  }
  if (STATE.settings.dock_right) document.body.classList.add("dock-right");
  if (document.getElementById("set-img-provider")) document.getElementById("set-img-provider").value = STATE.settings.image_provider || "auto";
  if (document.getElementById("set-max-threads")) document.getElementById("set-max-threads").value = STATE.settings.max_threads || 4;
  if (document.getElementById("set-bgm-vol")) document.getElementById("set-bgm-vol").value = STATE.settings.default_bgm_volume ?? 0.18;
  if (document.getElementById("set-use-nvenc")) document.getElementById("set-use-nvenc").checked = !!STATE.settings.use_nvenc;
  document.getElementById("mcp-json-box").textContent = JSON.stringify(STATE.mcpConfig, null, 2);
}

function updateProxyBadge(proxyStr, proto) {
  const b = document.getElementById("proxy-mode-badge");
  if (!b) return;
  const s = (proxyStr || "").trim().toLowerCase();
  if (!s || s === "trực tiếp" || s === "direct") {
    b.textContent = "Direct IP";
    b.className = "badge badge-tag";
  } else if (s.startsWith("socks") || proto === "socks5") {
    b.textContent = "Proxy SOCKS5";
    b.className = "badge badge-done";
  } else {
    b.textContent = "Proxy HTTP";
    b.className = "badge badge-done";
  }
}

async function checkCurrentIp() {
  const proxy = document.getElementById("set-proxy")?.value.trim() || "";
  const proto = getPillVal("proxy-proto-pills", "auto");
  const out = document.getElementById("ip-check-result");
  out.textContent = "⏳ Đang kiểm tra kết nối IP & độ trễ...";
  try {
    const r = await api(`/api/network/check-ip?proxy=${encodeURIComponent(proxy)}&protocol=${encodeURIComponent(proto)}`);
    if (r.ok) {
      out.textContent = `✓ [${r.mode}] IP: ${r.ip} · ${r.country} [${r.code}] (${r.city}) · ${r.latency_ms}ms`;
      updateProxyBadge(proxy, proto);
    } else {
      out.textContent = `✕ [${r.mode}] Lỗi kết nối Proxy: ${r.error}`;
    }
  } catch (e) { out.textContent = "✕ Không thể kiểm tra IP."; }
}

async function saveProxyQuick() {
  const proxy = document.getElementById("set-proxy")?.value.trim() || "";
  const proto = getPillVal("proxy-proto-pills", "auto");
  await api("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ proxy, proxy_protocol: proto }),
  });
  updateProxyBadge(proxy, proto);
  toast(proxy ? `✓ Đã lưu Proxy (${proto.toUpperCase()}) cho toàn hệ thống!` : "✓ Đã chuyển về Direct IP!");
}

async function clearProxyQuick() {
  document.getElementById("set-proxy").value = "";
  setPillVal("proxy-proto-pills", "auto");
  await saveProxyQuick();
}

async function saveSettings() {
  const payload = {
    theme: getPillVal("theme-pills", "ocean-slate"),
    accent: getPillVal("accent-pills", "apple-blue"),
    pet_icon: getPillVal("pet-pills", "🐱"),
    proxy: document.getElementById("set-proxy")?.value.trim() || "",
    proxy_protocol: getPillVal("proxy-proto-pills", "auto"),
    image_provider: document.getElementById("set-img-provider")?.value || "auto",
    max_threads: Number(document.getElementById("set-max-threads")?.value || 4),
    default_bgm_volume: Number(document.getElementById("set-bgm-vol")?.value || 0.18),
    use_nvenc: !!document.getElementById("set-use-nvenc")?.checked,
    muse_api_base_url: document.getElementById("set-muse-url")?.value.trim() || "https://openrouter.ai/api/v1",
    muse_api_key: document.getElementById("set-muse-key")?.value.trim() || "",
    gemini_api_key: document.getElementById("set-gemini").value.trim(),
    openai_api_key: document.getElementById("set-openai").value.trim(),
    anthropic_api_key: document.getElementById("set-anthropic").value.trim(),
    ollama_url: document.getElementById("set-ollama").value.trim(),
    output_dir: document.getElementById("set-output-dir").value.trim(),
    filename_template: document.getElementById("set-fname-tpl").value.trim(),
  };
  await api("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  applyTheme(payload.theme, payload.accent);
  toast("✓ Đã lưu toàn bộ cài đặt!");
}

function applyTheme(theme, accent) {
  document.body.setAttribute("data-theme", theme);
  document.body.setAttribute("data-accent", accent);
}

function copyMcpConfig() {
  navigator.clipboard.writeText(document.getElementById("mcp-json-box").textContent);
  toast("Đã copy cấu hình MCP JSON!");
}

/* ---------------- PET ASSISTANT (XP, LEVEL, SỔ TAY, MULTI-SESSION) ---------------- */
let PET_STATE = { xp: 60, level: 2, memories: [], sessions: [], active_session_id: "" };

async function loadPetState() {
  try {
    PET_STATE = await api("/api/pet/state");
    document.getElementById("pet-level-badge").textContent = `Lv.${PET_STATE.level || 1} · ${PET_STATE.xp || 0} XP`;
    const sel = document.getElementById("pet-session-select");
    const sessions = PET_STATE.sessions || [];
    sel.innerHTML = sessions.map(s => `<option value="${esc(s.id)}" ${s.id === PET_STATE.active_session_id ? "selected" : ""}>${esc(s.title)}</option>`).join("");
    renderPetSession();
  } catch (e) { console.error(e); }
}

function renderPetSession() {
  const sid = document.getElementById("pet-session-select")?.value || PET_STATE.active_session_id;
  const sess = (PET_STATE.sessions || []).find(s => s.id === sid) || (PET_STATE.sessions || [])[0];
  const body = document.getElementById("pet-messages");
  if (!sess || !body) return;
  body.innerHTML = (sess.messages || []).map(m => {
    const acts = m.suggested_prompt ? `<div class="row-flex" style="margin-top:8px;">
      <button class="btn btn-sm btn-primary" onclick="pushPetPrompt('image', ${jsArg(m.suggested_prompt)})">→ Tạo Ảnh</button>
      <button class="btn btn-sm" onclick="pushPetPrompt('video', ${jsArg(m.suggested_prompt)})">→ Tạo Video</button>
      <button class="btn btn-sm" onclick="pushPetPrompt('tutvip', ${jsArg(m.suggested_prompt)})">→ TUT VIP</button>
    </div>` : "";
    return `<div class="pet-msg ${m.role === "user" ? "user" : "bot"}">${esc(m.text)}${acts}</div>`;
  }).join("");
  body.scrollTop = body.scrollHeight;
}

async function petNewSession() {
  const res = await api("/api/pet/session", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
  PET_STATE = res.pet_state;
  await loadPetState();
  toast("Đã tạo phiên trò chuyện mới!");
}

function petSuggest5Prompts() {
  const prompts = [
    "Cinematic aerial drone shot of glowing futuristic Saigon skyline at sunset, 8k",
    "@linh_aodai walking through lantern-lit Hoi An ancient town in gentle evening rain, 8k",
    "@kai_warrior standing on neon cyberpunk rooftop overlooking holographic city, 8k",
    "Minimalist dark luxury finance studio with floating emerald glass infographic cards, 8k",
    "Ancient marble stoic statue bathed in golden morning volumetric sunbeams, 8k",
  ];
  const body = document.getElementById("pet-messages");
  body.innerHTML += `<div class="pet-msg bot">✨ <strong>5 Prompt Điện Ảnh 8K gợi ý:</strong>\n${prompts.map((p, i) => `${i + 1}. ${p}`).join("\n")}
    <div class="row-flex" style="margin-top:8px;">
      <button class="btn btn-sm btn-primary" onclick="pushPetPrompt('image', ${jsArg(prompts.join('\n'))})">→ Đẩy cả 5 sang Tạo Ảnh</button>
      <button class="btn btn-sm" onclick="pushPetPrompt('video', ${jsArg(prompts.join('\n'))})">→ Đẩy cả 5 sang Tạo Video</button>
    </div></div>`;
  body.scrollTop = body.scrollHeight;
}

function openPetMemoryModal() {
  const mems = PET_STATE.memories || [];
  openModal(`
    <div class="card-header"><strong>📒 Sổ Tay Ghi Nhớ Phong Cách Của Miu Studio</strong><button class="btn btn-sm" onclick="closeModal()">✕</button></div>
    <div class="row-flex" style="flex-wrap:nowrap; margin-bottom:12px;">
      <input type="text" id="pet-mem-input" placeholder="Thêm ghi nhớ (vd: Luôn dùng tông màu phim Kodak, ánh sáng ấm...)" />
      <button class="btn btn-primary btn-sm" style="white-space:nowrap;" onclick="addPetMemory()">+ Lưu</button>
    </div>
    <div style="display:flex; flex-direction:column; gap:8px;">
      ${mems.map(m => `<div class="row-flex" style="justify-content:space-between; padding:8px 10px; background:var(--bg-input); border:1px solid var(--border); border-radius:8px;">
        <span style="font-size:13px;">• ${esc(m.text)}</span>
        <button class="btn btn-sm btn-danger" onclick="deletePetMemory(${jsArg(m.id)})">✕</button>
      </div>`).join("") || `<div class="muted">Chưa có ghi nhớ nào.</div>`}
    </div>
  `);
}

async function addPetMemory() {
  const txt = document.getElementById("pet-mem-input")?.value.trim();
  if (!txt) return;
  const r = await api("/api/pet/memory", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: txt }) });
  PET_STATE = r.pet_state;
  openPetMemoryModal();
  toast("✓ Đã ghi vào Sổ tay của Miu!");
}

async function deletePetMemory(id) {
  const r = await api(`/api/pet/memory/${id}`, { method: "DELETE" });
  PET_STATE = r.pet_state;
  openPetMemoryModal();
}

function togglePet() {
  document.getElementById("pet-panel").classList.toggle("open");
}

async function petDiagnoseSystem() {
  const hw = await api("/api/hardware");
  const body = document.getElementById("pet-messages");
  body.innerHTML += `<div class="pet-msg bot">🩺 Chẩn đoán hệ thống:\n• OS: ${esc(hw.os)}\n• CPU: ${hw.cpu_cores} nhân · RAM: ${hw.ram_gb} GB\n• FFmpeg: ${hw.ffmpeg_ready ? "✓ Sẵn sàng" : "✕ Thiếu"}\n• NVENC GPU: ${hw.nvenc_ready ? "✓ Có hỗ trợ" : "CPU x264"}\n• Khuyên dùng: ${hw.recommended_threads} luồng.</div>`;
  body.scrollTop = body.scrollHeight;
}

async function sendPetChat() {
  const inp = document.getElementById("pet-input");
  const msg = inp.value.trim();
  if (!msg) return;
  inp.value = "";
  const body = document.getElementById("pet-messages");
  body.innerHTML += `<div class="pet-msg user">${esc(msg)}</div>`;
  body.scrollTop = body.scrollHeight;

  // Smart auto-detect bulk account paste (email|key)
  if (msg.includes("|") && msg.length > 10) {
    try {
      const r = await api("/api/accounts/bulk", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lines: msg, group: "Kho Chính", provider: "Gemini API" }),
      });
      body.innerHTML += `<div class="pet-msg bot">✓ Mình đã tự động nạp ${r.added} tài khoản vào Kho Chính!</div>`;
      loadAccounts();
      body.scrollTop = body.scrollHeight;
      return;
    } catch (_) {}
  }

  try {
    const res = await api("/api/pet/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: msg }),
    });
    const sp = res.suggested_prompt || msg;
    body.innerHTML += `<div class="pet-msg bot">${esc(res.reply)}
      <div class="row-flex" style="margin-top:8px;">
        <button class="btn btn-sm btn-primary" onclick="pushPetPrompt('image', ${jsArg(sp)})">→ Tạo Ảnh</button>
        <button class="btn btn-sm" onclick="pushPetPrompt('video', ${jsArg(sp)})">→ Tạo Video</button>
        <button class="btn btn-sm" onclick="pushPetPrompt('tutvip', ${jsArg(msg)})">→ TUT VIP</button>
      </div>
    </div>`;
    if (res.level && res.xp !== undefined) {
      document.getElementById("pet-level-badge").textContent = `Lv.${res.level} · ${res.xp} XP`;
    }
    body.scrollTop = body.scrollHeight;
  } catch (e) { toast("Lỗi Miu AI: " + e.message); }
}

function pushPetPrompt(target, text) {
  switchView(target);
  if (target === "image") document.getElementById("img-prompt").value = text;
  if (target === "video") document.getElementById("vid-prompt").value = text;
  if (target === "tutvip") document.getElementById("tut-topic").value = text;
  togglePet();
}

/* ---------------- MODAL & HELPERS ---------------- */
function openModal(html) {
  document.getElementById("modal-box").innerHTML = html;
  document.getElementById("modal-backdrop").classList.add("open");
}
function closeModal() {
  document.getElementById("modal-backdrop").classList.remove("open");
}

function previewMedia(type, path, caption) {
  const url = fileUrl(path);
  let mediaEl = "";
  if (type === "VIDEO") mediaEl = `<video src="${url}" controls autoplay style="width:100%; max-height:68vh; border-radius:10px; background:#000;"></video>`;
  else if (type === "AUDIO") mediaEl = `<audio src="${url}" controls autoplay style="width:100%; margin:20px 0;"></audio>`;
  else mediaEl = `<img src="${url}" style="width:100%; max-height:68vh; object-fit:contain; border-radius:10px; background:#000;" />`;

  openModal(`
    <div class="card-header">
      <strong>${esc(caption || path)}</strong>
      <div class="row-flex">
        <button class="btn btn-sm" onclick="openExplorer(${jsArg(path)})">📂 Mở vị trí tệp</button>
        <button class="btn btn-sm" onclick="closeModal()">✕ Đóng</button>
      </div>
    </div>
    ${mediaEl}
    <div class="muted" style="margin-top:8px;">${esc(path)}</div>
  `);
}

async function openExplorer(path) {
  await api("/api/open-explorer", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path: path || STATE.outputDir }),
  });
}

async function uploadFiles(fileList) {
  const fd = new FormData();
  for (const f of fileList) fd.append("files", f);
  const res = await fetch("/api/upload", { method: "POST", body: fd });
  return await res.json();
}

/* ---------------- INIT ---------------- */
window.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".nav-item").forEach(el => el.addEventListener("click", () => switchView(el.dataset.view)));

  setupPills("img-provider-pills");
  setupPills("img-aspect-pills");
  setupPills("img-quality-pills");
  setupPills("img-mode-pills");
  setupPills("img-grid-pills");
  setupPills("img-color-pills");
  setupPills("img-status-filter", v => { STATE.imgStatusFilter = v; loadJobs(); });
  document.getElementById("view-video").addEventListener("click", updateVideoSummary);
  document.getElementById("view-video").addEventListener("change", updateVideoSummary);
  updateVideoSummary();
  setupPills("vid-mode-pills");
  setupPills("vid-motion-pills");
  setupPills("vid-aspect-pills");
  setupPills("vid-dur-pills");
  setupPills("vid-res-pills");
  setupPills("vid-status-filter", v => { STATE.vidStatusFilter = v; loadJobs(); });
  setupPills("turbo-aspect-pills");
  setupPills("turbo-dur-pills");
  setupPills("char-cat-filter", v => { STATE.charCatFilter = v; renderCharactersGrid(); });
  setupPills("lib-filter-pills", v => { STATE.libFilter = v; loadLibrary(); });
  setupPills("theme-pills", v => applyTheme(v, getPillVal("accent-pills", "apple-blue")));
  setupPills("accent-pills", v => applyTheme(getPillVal("theme-pills", "ocean-slate"), v));
  setupPills("proxy-proto-pills");
  setupPills("pet-pills", v => {
    document.getElementById("pet-fab").textContent = v;
    document.getElementById("pet-header-icon").textContent = v;
  });

  // Settings tabs
  document.querySelectorAll("#settings-tabs .tab-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#settings-tabs .tab-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll(".stab-pane").forEach(p => p.style.display = p.id === btn.dataset.stab ? "block" : "none");
    });
  });

  // 12 Filename variables pills
  document.getElementById("fname-vars").innerHTML = FNAME_VARS.map(v =>
    `<div class="pill" onclick="document.getElementById('set-fname-tpl').value += '_' + '${v}'">${v}</div>`
  ).join("");

  // Topbar & Sidebar buttons
  document.getElementById("btn-cycle-theme").addEventListener("click", () => {
    const cur = document.body.getAttribute("data-theme") || "ocean-slate";
    const next = THEMES[(THEMES.indexOf(cur) + 1) % THEMES.length];
    applyTheme(next, document.body.getAttribute("data-accent") || "apple-blue");
    toast("Đã đổi chủ đề: " + next);
  });
  document.getElementById("btn-dock-right").addEventListener("click", e => {
    document.body.classList.toggle("dock-right");
    e.currentTarget.classList.toggle("active");
    toast(document.body.classList.contains("dock-right") ? "Đã đảo cột menu sang phải!" : "Đã đưa cột menu về bên trái!");
  });
  document.getElementById("btn-compact").addEventListener("click", e => {
    document.body.classList.toggle("compact-mode");
    e.currentTarget.classList.toggle("active");
  });
  document.getElementById("btn-detect-hw").addEventListener("click", async () => {
    const hw = await api("/api/hardware?apply=true");
    toast(`Đo Máy Xong: ${hw.cpu_cores} nhân · ${hw.ram_gb}GB RAM → Đặt tối ưu ${hw.recommended_threads} luồng!`);
    loadDashboard();
  });
  document.getElementById("btn-open-output").addEventListener("click", () => openExplorer(STATE.outputDir));
  document.getElementById("pet-fab").addEventListener("click", togglePet);

  // TXT loaders
  document.getElementById("img-txt-file").addEventListener("change", async e => {
    const f = e.target.files[0];
    if (f) document.getElementById("img-prompt").value = await f.text();
  });
  document.getElementById("vid-txt-file").addEventListener("change", async e => {
    const f = e.target.files[0];
    if (f) document.getElementById("vid-prompt").value = await f.text();
  });
  document.getElementById("turbo-txt-file").addEventListener("change", async e => {
    const f = e.target.files[0];
    if (f) {
      document.getElementById("turbo-prompts").value = await f.text();
      document.getElementById("turbo-prompts").dispatchEvent(new Event("input"));
    }
  });
  document.getElementById("turbo-prompts").addEventListener("input", e => {
    const n = e.target.value.split(/\r?\n/).map(x => x.trim()).filter(Boolean).length;
    document.getElementById("turbo-line-count").textContent = `${n} dòng → ${n} video`;
  });
  document.getElementById("pet-img-upload").addEventListener("change", async e => {
    const f = e.target.files[0];
    if (!f) return;
    const res = await uploadFiles([f]);
    const p = res.files[0]?.path || "";
    const stem = f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ");
    const sp = `Cinematic 8k visual inspired by ${stem}, ultra detailed lighting, shallow depth of field, smooth camera movement`;
    const body = document.getElementById("pet-messages");
    body.innerHTML += `<div class="pet-msg bot">🖼️ Đã nhận ảnh mẫu <strong>${esc(f.name)}</strong>!\nPROMPT gợi ý: ${esc(sp)}
      <div class="row-flex" style="margin-top:8px;">
        <button class="btn btn-sm btn-primary" onclick="pushPetPrompt('image', ${jsArg(sp)})">→ Tạo Ảnh</button>
        <button class="btn btn-sm" onclick="sendImageToVideo(${jsArg(p)}, ${jsArg(sp)})">→ Tạo Video I2V</button>
      </div></div>`;
    body.scrollTop = body.scrollHeight;
  });
  document.getElementById("img-prompt").addEventListener("input", e => {
    document.getElementById("img-char-count").textContent = `${e.target.value.length} ký tự · Hỗ trợ chèn @tag nhân vật`;
  });

  // File uploads
  document.getElementById("img-ref-upload").addEventListener("change", async e => {
    const res = await uploadFiles(e.target.files);
    STATE.imgRefPaths = res.files.map(x => x.path);
    document.getElementById("img-ref-list").innerHTML = res.files.map(x => `<span class="badge badge-done">${esc(x.filename)}</span>`).join("");
  });
  document.getElementById("vid-folder-upload").addEventListener("change", async e => {
    try {
      const files = Array.from(e.target.files).filter(file => /\.(png|jpe?g|webp|bmp)$/i.test(file.name));
      files.sort((a, b) => a.webkitRelativePath.localeCompare(b.webkitRelativePath, "vi", { numeric: true }));
      if (!files.length) return toast("Thư mục chưa có ảnh hỗ trợ.");
      const result = await uploadFiles(files, "video");
      STATE.vidPairPaths = result.files.map(file => file.path);
      document.getElementById("vid-pair-list").textContent = `Đã nạp ${result.files.length} ảnh theo thứ tự tên tệp.`;
      document.querySelector('#vid-mode-pills [data-val="folder"]').click();
    } catch (error) { toast(error.message); }
  });
  document.getElementById("vid-pair-upload").addEventListener("change", async e => {
    const res = await uploadFiles(e.target.files);
    STATE.vidPairPaths = res.files.map(x => x.path);
    document.getElementById("vid-pair-list").innerHTML = `<span class="badge badge-done">Đã nạp ${res.files.length} ảnh (I2V / Ghép cặp Cảnh)</span>`;
  });
  document.getElementById("char-img-upload").addEventListener("change", async e => {
    const res = await uploadFiles(e.target.files);
    STATE.charUploadPaths = res.files.map(x => x.path);
    document.getElementById("char-upload-preview").textContent = `Đã tải ${res.files.length} ảnh tham chiếu.`;
  });
  document.getElementById("char-autogroup-input").addEventListener("change", async e => {
    if (!e.target.files.length) return;
    const fd = new FormData();
    for (const f of e.target.files) fd.append("files", f);
    fd.append("category", document.getElementById("char-cat").value);
    const res = await fetch("/api/characters/auto-group", { method: "POST", body: fd }).then(r => r.json());
    toast(`Đã tự gom thành ${res.created.length} gói @tag!`);
    loadCharacters();
  });
  document.getElementById("merge-file-upload").addEventListener("change", async e => {
    const res = await uploadFiles(e.target.files);
    mergeQueue.push(...res.files.map(x => x.path));
    renderMergeQueue();
  });
  document.getElementById("merge-bgm-upload").addEventListener("change", async e => {
    const res = await uploadFiles(e.target.files);
    if (res.files[0]) {
      STATE.mergeBgmPath = res.files[0].path;
      document.getElementById("merge-bgm-label").textContent = res.files[0].filename;
    }
  });
  document.getElementById("audio-src-upload").addEventListener("change", async e => {
    const res = await uploadFiles(e.target.files);
    if (res.files[0]) document.getElementById("audio-input-path").value = res.files[0].path;
  });
  document.getElementById("audio-bgm-upload").addEventListener("change", async e => {
    const res = await uploadFiles(e.target.files);
    if (res.files[0]) {
      STATE.audioBgmPath = res.files[0].path;
      document.getElementById("audio-bgm-label").textContent = res.files[0].filename;
    }
  });

  document.getElementById("acc-import-json").addEventListener("change", async e => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      const parsed = JSON.parse(await f.text());
      const res = await api("/api/accounts/import-json", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(parsed),
      });
      toast(`✓ Đã nhập ${res.imported} tài khoản từ JSON!`);
      loadAccounts();
    } catch (err) { toast("File JSON không hợp lệ: " + err.message); }
  });

  // Initial load + live auto-refresh every 3s for active jobs/projects
  loadSettings();
  loadDashboard();
  loadSkillsAndVoices();
  loadCharacters();
  loadAccounts();
  loadPetState();
  setInterval(() => {
    const active = document.querySelector(".view-section.active")?.id;
    if (active === "view-dashboard") loadDashboard();
    if (active === "view-image" || active === "view-video") loadJobs();
    if (active === "view-tutvip") loadProjects();
  }, 3000);
});

async function updateFromGitHub() {
  const button = document.getElementById("github-update-button");
  const status = document.getElementById("github-update-status");
  button.disabled = true;
  status.textContent = "Đang kiểm tra bản mới…";
  try {
    const response = await fetch("/api/update", { method: "POST" });
    const update = await response.json();
    if (!response.ok) throw new Error(update.detail);
    if (!update.updated) {
      status.textContent = `Đang dùng bản mới nhất (${update.version}).`;
      return;
    }
    status.textContent = `Đang khởi động lại QUÂN MUSE ${update.version}…`;
    for (let attempt = 0; attempt < 60; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 1000));
      try {
        const check = await fetch("/api/update/status", { cache: "no-store" });
        if (check.ok && (await check.json()).version === update.version) {
          window.location.reload();
          return;
        }
      } catch {
        // The local server is restarting.
      }
    }
    throw new Error("Chưa kết nối lại được. Hãy mở RUN_MUSE_STUDIO.bat.");
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}
