import test from "node:test";
import assert from "node:assert/strict";
import * as H3 from "../../packages/colab/studio/h3-api.js";

const draft = (fields) => ({ prompt: "street", duration: "5", aspect: "16:9 (Widescreen)", refMethod: "refs",
  images: [], videos: [], audios: [], anchors: [], ...fields });
const item = (name) => ({ name, file: { size: 512 } });
const read = async (it) => it.name;

test("new and legacy drafts default to MiniMax H3 at 480P in both Studio entry points", async () => {
  assert.deepEqual(H3.RESOLUTIONS.map(([key]) => key), ["480P", "768P", "2K"]);
  for (const standalone of [true, false]) {
    for (const saved of [{}, { res: "480" }, { res: "720" }, { cloudRes: "720P" }]) {
      const settings = H3.draftSettings(saved, standalone);
      assert.deepEqual(settings, { backend: "api", cloudRes: "480P" });
      assert.equal((await H3.payload(draft({ ...saved, ...settings }))).resolution, "480P");
    }
  }
});

test("embedded Studio honors the operator default and saved project choices", () => {
  assert.equal(H3.draftSettings({}, false, "colab").backend, "colab");
  assert.equal(H3.draftSettings({ backend: "colab" }, false, "api").backend, "colab");
  const saved = { backend: "api", cloudRes: "2K" };
  assert.deepEqual(H3.draftSettings(saved, false, "colab"), saved);
  assert.equal(H3.draftSettings({ backend: "colab" }, true, "colab").backend, "api");
});

test("text-only sends no ComfyUI inputs", async () => {
  assert.deepEqual(await H3.payload(draft({ seed: 1, speed: "turbo", res: "480" })), {
    prompt: "street", duration: 5, ratio: "16:9", resolution: "480P",
  });
  assert.equal(H3.isCloud({ meta: { mode: "t2v" } }), false);
  assert.equal(H3.isCloud({ meta: { backend: "api" } }), true);
});

test("earlier records migrate the video key and keep the original task ID", () => {
  const old = { id: "vendor:123", taskId: "123", meta: { backend: "vendor" },
    blobKey: "out:vendor:123", error: "Vendor 生成失败" };
  const job = H3.restoreJob(old);
  assert.ok(H3.isCloud(job));
  assert.equal(job.error, "视频生成失败");
  assert.equal(job.id, "api:123");
  assert.equal(job.taskId, "123");
  assert.equal(job.blobKey, "out:api:123");
  assert.ok(!JSON.stringify(job).toLowerCase().includes("vendor"));
  assert.deepEqual(H3.restoreJob(structuredClone(job)), job);
  assert.equal(H3.restoreJob(undefined), undefined);
  assert.equal(H3.isCloud(H3.restoreJob({ id: "other", meta: { mode: "t2v" } })), false);
});

test("native resolution is independent of Colab and survives frames and reuse", async () => {
  for (const cloudRes of ["480P", "768P", "2K"]) {
    const f = draft({ cloudRes, res: "480", aspect: "9:16 (Portrait Widescreen)" });
    assert.equal(H3.draftSettings(f, true).cloudRes, cloudRes);
    assert.equal((await H3.payload(f)).resolution, cloudRes);
    assert.equal((await H3.payload({ ...f, refMethod: "frames", firstFrame: item("a.png") }, read)).resolution, cloudRes);
    assert.equal(H3.recordedResolution(cloudRes), cloudRes);
  }
  assert.equal(H3.savedResolution("768"), "768P");
  assert.equal(H3.recordedResolution(undefined), "768P");
  await assert.rejects(H3.payload(draft({ cloudRes: "1080P" })));
});

test("image, video and audio references retain order and ignore the inactive first-frame tab", async () => {
  const f = draft({ firstFrame: item("first.png"), images: [item("a.png"), item("b.JPG")],
    videos: [item("move.mp4")], audios: [item("audio.wav")] });
  const post = await H3.payload(f, read);
  assert.deepEqual(post.assets, [{ role: "reference_image", url: "a.png" }, { role: "reference_image", url: "b.JPG" },
    { role: "reference_video", url: "move.mp4" }, { role: "reference_audio", url: "audio.wav" }]);
  f.refMethod = "frames";
  f.lastFrame = item("end.png");
  const frames = await H3.payload(f, read);
  assert.equal(frames.ratio, "adaptive");
  assert.deepEqual(frames.assets, [{ role: "first_frame", url: "first.png" }, { role: "last_frame", url: "end.png" }]);
});

test("unsupported choices and oversize bodies are rejected before reading files", async () => {
  for (const fields of [{ duration: 3 }, { duration: 5.5 }, { duration: 16 }, { aspect: "3:2" }, { prompt: " " },
    { refMethod: "frames" }, { anchors: [{}] }, { videos: [{ ...item("v.mp4"), useAudio: true }] },
    { videos: [item("v.mkv")] }, { audios: [item("sound.mp3")] }, { images: [item("x.mov")] },
    { videos: [{ name: "v.mp4", file: { size: 48 * 1024 * 1024 } }] }]) {
    assert.ok(H3.validate(draft(fields)));
    await assert.rejects(H3.payload(draft(fields), read));
  }
});

test("only local tunnel targets may receive cross-origin assets", () => {
  assert.equal(H3.base("same", ""), "/_gate/h3-api");
  assert.equal(H3.base("remote", "http://localhost:8080/"), "http://localhost:8080/_gate/h3-api");
  assert.throws(() => H3.base("remote", "https://example.org/"));
});
