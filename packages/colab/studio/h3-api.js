// Browser side of the gate's MiniMax-H3 adapter. No provider credentials live here.
export const RATIOS = ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"];
export const DEFAULT_RESOLUTION = "480P";
export const RESOLUTIONS = [DEFAULT_RESOLUTION, "768P", "2K"].map((key) => [key, key + " · 原生"]);
export const isCloud = (j) => j.meta?.backend === "api";
const validResolution = (value) => RESOLUTIONS.some(([key]) => key === value);
export const savedResolution = (value) => {
  if (value === "768") return "768P";
  return validResolution(value) ? value : DEFAULT_RESOLUTION;
};
// API jobs recorded before the resolution field was added were generated at 768P.
export const recordedResolution = (value) => savedResolution(value ?? "768P");

// Standalone Studio always opens on the API. Embedded drafts can opt into the GPU workflow.
export function draftSettings(draft, standalone, defaultBackend = "api") {
  return {
    backend: !standalone && (draft.backend || defaultBackend) === "colab" ? "colab" : "api",
    cloudRes: savedResolution(draft.cloudRes),
  };
}

// Keep the task UUID stable across changes to the local record format.
export function restoreJob(job) {
  if (!job?.taskId || !job.meta || job.meta.backend === "colab") return job;
  const previous = job.id.split(":")[0];
  if (previous === "api" && isCloud(job)) return job;
  const id = "api:" + job.taskId;
  if (job.blobKey === "out:" + job.id) job.blobKey = "out:" + id;
  job.id = id;
  job.meta.backend = "api";
  if (job.error) job.error = "视频生成失败";
  delete job.errorDetail;
  return job;
}

const TYPES = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp",
  mp4: "video/mp4", mov: "video/quicktime", wav: "audio/wav", mp3: "audio/mpeg", flac: "audio/flac", m4a: "audio/mp4" };

export function inputs(f) {
  if (f.refMethod === "frames") {
    return [["first_frame", f.firstFrame], ["last_frame", f.lastFrame]].filter(([, item]) => item);
  }
  return [...f.images.map((it) => ["reference_image", it]), ...f.videos.map((it) => ["reference_video", it]),
    ...f.audios.map((it) => ["reference_audio", it])];
}

export function validate(f) {
  if (!validResolution(f.cloudRes ?? DEFAULT_RESOLUTION)) return "请重新选择清晰度";
  const seconds = Number(f.duration);
  if (!Number.isInteger(seconds) || seconds < 4 || seconds > 15) return "请输入 4–15 之间的整数秒";
  if (!f.prompt.trim() || [...f.prompt].length > 20000) return "请输入 1–20000 字的画面描述";
  if (f.refMethod === "frames") {
    if (!f.firstFrame) return "请先添加首帧，或切回参考模式";
  } else {
    if (!RATIOS.includes(f.aspect.split(" ")[0])) return "请选择支持的画幅";
    if (f.anchors.length) return "当前模式不支持时间锚点，请移除锚点或使用 Colab";
    if (f.videos.some((it) => it.useAudio)) return "请关闭「同时参考原声」，需要声音时请单独添加音频";
    if (f.audios.length && !f.images.length && !f.videos.length) return "参考声音需要搭配参考图或视频";
  }
  let size = 0;
  for (const [role, it] of inputs(f)) {
    const mime = TYPES[it.name.split(".").pop().toLowerCase()];
    const type = role.endsWith("frame") ? "image" : role.slice(10);
    if (!it.file.size || !mime?.startsWith(type + "/")) return "不支持该素材，请检查文件类型和大小：" + it.name;
    size += 4 * Math.ceil(it.file.size / 3);
  }
  if (size + new Blob([JSON.stringify(f.prompt)]).size + 4096 >= 64 * 1024 * 1024) return "编码后超过网关的 64 MiB 限制，请缩小素材";
  return "";
}

function encode(it) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("无法读取 " + it.name));
    reader.onload = () => resolve(reader.result);
    reader.readAsDataURL(it.file.slice(0, it.file.size, TYPES[it.name.split(".").pop().toLowerCase()]));
  });
}

export async function payload(f, read = encode) {
  const error = validate(f);
  if (error) throw new Error(error);
  const data = { prompt: f.prompt, duration: Number(f.duration), resolution: f.cloudRes ?? DEFAULT_RESOLUTION,
    ratio: f.refMethod === "frames" ? "adaptive" : f.aspect.split(" ")[0] };
  const assets = [];
  for (const [role, item] of inputs(f)) assets.push({ role, url: await read(item) });
  if (assets.length) data.assets = assets;
  return data;
}

// A cross-origin submission from the standard local SSH tunnel may go only to a local gate.
export function base(mode, gateBase) {
  if (mode === "same") return "/_gate/h3-api";
  const url = new URL(gateBase);
  if (!["localhost", "127.0.0.1", "[::1]"].includes(url.hostname) || !["http:", "https:"].includes(url.protocol))
    throw new Error("请通过网关的 /_gate/studio 打开 MiniMax H3");
  return url.origin + "/_gate/h3-api";
}

export async function call(root, path = "", body) {
  const headers = { "X-Kit-Studio": "1" };
  const init = { headers, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(path ? 310000 : 3500) };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.method = "POST";
    init.body = JSON.stringify(body);
  }
  const res = await fetch(root + path, init);
  if (res.ok && path.endsWith("/content")) {
    if (!res.headers.get("Content-Type")?.startsWith("video/mp4")) throw new Error("没有收到视频文件");
    const blob = await res.blob();
    if (!blob.size) throw new Error("视频文件为空");
    return blob;
  }
  const data = await res.json().catch(() => null);
  const retry = Number(res.headers.get("Retry-After")) || 0;
  if (!res.ok || !data) {
    const error = new Error(data?.message || ("网关请求失败 (HTTP " + res.status + ")"));
    error.retry = retry;
    throw error;
  }
  return { ...data, retry };
}
