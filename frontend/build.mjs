// 화면을 frontend/dist로 묶음.  사용: node build.mjs [--watch]
// 화면과 API 서버의 주소가 다르면 API_BASE를 지정합니다. 예: API_BASE=https://api.example.com/api node build.mjs
import { build, context } from "esbuild";
import { cpSync, mkdirSync, rmSync } from "node:fs";

const watch = process.argv.includes("--watch");
const options = {
  entryPoints: { app: "src/main.tsx" },
  outdir: "dist/assets",
  bundle: true,
  format: "esm",
  target: "es2020",
  jsx: "automatic",
  minify: !watch,
  sourcemap: watch,
  define: {
    __API_BASE__: JSON.stringify(process.env.API_BASE || "/api"),
    "process.env.NODE_ENV": JSON.stringify(watch ? "development" : "production"),
  },
  logLevel: "info",
};

rmSync("dist", { recursive: true, force: true });
mkdirSync("dist/assets", { recursive: true });
cpSync("index.html", "dist/index.html");
if (watch) {
  const ctx = await context(options);
  await ctx.watch();
  console.log("바뀌는 파일을 지켜보는 중입니다. 서버(uvicorn)를 켜 두고 http://localhost:8000 을 새로고침하세요.");
} else {
  await build(options);
}
