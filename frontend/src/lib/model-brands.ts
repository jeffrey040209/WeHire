import claudeLogo from "@lobehub/icons-static-svg/icons/claude-color.svg";
import openaiLogo from "@lobehub/icons-static-svg/icons/openai.svg";
import gemmaLogo from "@lobehub/icons-static-svg/icons/gemma-color.svg";
import geminiLogo from "@lobehub/icons-static-svg/icons/gemini-color.svg";
import qwenLogo from "@lobehub/icons-static-svg/icons/qwen-color.svg";
import deepseekLogo from "@lobehub/icons-static-svg/icons/deepseek-color.svg";
import metaLogo from "@lobehub/icons-static-svg/icons/meta-color.svg";
import mistralLogo from "@lobehub/icons-static-svg/icons/mistral-color.svg";
import zhipuLogo from "@lobehub/icons-static-svg/icons/zhipu-color.svg";
import kimiLogo from "@lobehub/icons-static-svg/icons/kimi.svg";
import minimaxLogo from "@lobehub/icons-static-svg/icons/minimax-color.svg";
import nvidiaLogo from "@lobehub/icons-static-svg/icons/nvidia-color.svg";
import microsoftLogo from "@lobehub/icons-static-svg/icons/microsoft-color.svg";
import ibmLogo from "@lobehub/icons-static-svg/icons/ibm.svg";
import xaiLogo from "@lobehub/icons-static-svg/icons/grok.svg";
import cohereLogo from "@lobehub/icons-static-svg/icons/cohere-color.svg";
import baiduLogo from "@lobehub/icons-static-svg/icons/baidu-color.svg";
import tencentLogo from "@lobehub/icons-static-svg/icons/hunyuan-color.svg";
import xiaomiLogo from "@lobehub/icons-static-svg/icons/xiaomimimo.svg";
import stepfunLogo from "@lobehub/icons-static-svg/icons/stepfun-color.svg";
import yiLogo from "@lobehub/icons-static-svg/icons/yi.svg";
import lingLogo from "@lobehub/icons-static-svg/icons/ling-color.svg";
import lgLogo from "@lobehub/icons-static-svg/icons/lg-color.svg";
import ai21Logo from "@lobehub/icons-static-svg/icons/ai21.svg";
import upstageLogo from "@lobehub/icons-static-svg/icons/upstage-color.svg";
import ai2Logo from "@lobehub/icons-static-svg/icons/ai2-color.svg";
import longcatLogo from "@lobehub/icons-static-svg/icons/longcat.svg";
import amazonLogo from "@lobehub/icons-static-svg/icons/nova-color.svg";
import nousLogo from "@lobehub/icons-static-svg/icons/nousresearch.svg";
import liquidLogo from "@lobehub/icons-static-svg/icons/liquid.svg";
import inceptionLogo from "@lobehub/icons-static-svg/icons/inception.svg";
import internlmLogo from "@lobehub/icons-static-svg/icons/internlm-color.svg";
import baichuanLogo from "@lobehub/icons-static-svg/icons/baichuan-color.svg";
import bytedanceLogo from "@lobehub/icons-static-svg/icons/doubao-color.svg";
import skyworkLogo from "@lobehub/icons-static-svg/icons/skywork-color.svg";

/**
 * The company behind an AI model, guessed from its id (e.g. "Qwen3-Coder-30B-A3B" → Alibaba), for the Models page.
 * Logos from @lobehub/icons-static-svg (MIT). mono logos are one colour (drawn near-black on the white logo tile);
 * the rest keep their brand colours. Unknown ids (self-hosted fine-tunes) get no brand.
 */
export type ModelBrand = { name: string; logo: string; mono: boolean; accent: string };

/** An imported SVG is a URL string under Turbopack and { src } under webpack. */
type Imported = string | { src: string };
const url = (logo: Imported) => typeof logo === "string" ? logo : logo.src;

const BRANDS: (Omit<ModelBrand, "logo"> & { logo: Imported; match: RegExp })[] = [
  { name: "Anthropic", logo: claudeLogo, mono: false, accent: "#d97757", match: /claude/i },
  { name: "OpenAI", logo: openaiLogo, mono: true, accent: "#10a37f", match: /\bgpt|\bo[134]\b|o[134]-|codex|openai/i },
  { name: "Google", logo: gemmaLogo, mono: false, accent: "#4285f4", match: /gemma/i },
  { name: "Google", logo: geminiLogo, mono: false, accent: "#4285f4", match: /gemini/i },
  // Fine-tunes whose names don't say their base model: shown with the base model's logo.
  { name: "Blackfrost AI · based on Alibaba Qwen", logo: qwenLogo, mono: false, accent: "#615ced", match: /cyber-?frost|blackfrost/i },
  { name: "Alibaba", logo: qwenLogo, mono: false, accent: "#615ced", match: /qwen|qwq/i },
  { name: "DeepSeek", logo: deepseekLogo, mono: false, accent: "#4d6bfe", match: /deepseek/i },
  { name: "Nous Research", logo: nousLogo, mono: true, accent: "#6b7280", match: /hermes/i },
  { name: "Meta", logo: metaLogo, mono: false, accent: "#0081fb", match: /llama|\bmuse\b/i },
  { name: "Mistral AI", logo: mistralLogo, mono: false, accent: "#fa520f", match: /mistral|ministral|magistral|codestral|devstral|pixtral/i },
  { name: "Zhipu AI", logo: zhipuLogo, mono: false, accent: "#3859ff", match: /\bglm|chatglm|zhipu/i },
  { name: "Moonshot AI", logo: kimiLogo, mono: true, accent: "#1783ff", match: /kimi|moonshot/i },
  { name: "MiniMax", logo: minimaxLogo, mono: false, accent: "#f23f5d", match: /minimax|abab/i },
  { name: "NVIDIA", logo: nvidiaLogo, mono: false, accent: "#76b900", match: /nemotron|nvidia/i },
  { name: "Microsoft", logo: microsoftLogo, mono: false, accent: "#00a4ef", match: /\bphi-?\d/i },
  { name: "IBM", logo: ibmLogo, mono: true, accent: "#1f70c1", match: /granite/i },
  { name: "xAI", logo: xaiLogo, mono: true, accent: "#8b8b8b", match: /grok/i },
  { name: "Cohere", logo: cohereLogo, mono: false, accent: "#39594d", match: /command|\baya\b|cohere/i },
  { name: "Baidu", logo: baiduLogo, mono: false, accent: "#2932e1", match: /ernie|wenxin/i },
  { name: "Tencent", logo: tencentLogo, mono: false, accent: "#0052d9", match: /hunyuan|tencent/i },
  { name: "Xiaomi", logo: xiaomiLogo, mono: true, accent: "#ff6900", match: /mimo|xiaomi/i },
  { name: "StepFun", logo: stepfunLogo, mono: false, accent: "#01a9f4", match: /^step[-\s]?\d|stepfun/i },
  { name: "01.AI", logo: yiLogo, mono: true, accent: "#003425", match: /^yi-/i },
  { name: "Ant Group", logo: lingLogo, mono: false, accent: "#1677ff", match: /^ling|^ring-/i },
  { name: "LG AI Research", logo: lgLogo, mono: false, accent: "#a50034", match: /exaone/i },
  { name: "AI21 Labs", logo: ai21Logo, mono: true, accent: "#e91e63", match: /jamba/i },
  { name: "Upstage", logo: upstageLogo, mono: false, accent: "#805cfb", match: /solar/i },
  { name: "Ai2", logo: ai2Logo, mono: false, accent: "#f0529c", match: /olmo|molmo|tulu/i },
  { name: "Meituan", logo: longcatLogo, mono: true, accent: "#29e154", match: /longcat/i },
  { name: "Amazon", logo: amazonLogo, mono: false, accent: "#ff9900", match: /\bnova\b|amazon/i },
  { name: "Liquid AI", logo: liquidLogo, mono: true, accent: "#7c3aed", match: /\blfm/i },
  { name: "Inception", logo: inceptionLogo, mono: true, accent: "#111827", match: /mercury/i },
  { name: "Shanghai AI Lab", logo: internlmLogo, mono: false, accent: "#1b3882", match: /internlm|intern-?s1/i },
  { name: "Baichuan", logo: baichuanLogo, mono: false, accent: "#ff6933", match: /baichuan/i },
  { name: "ByteDance", logo: bytedanceLogo, mono: false, accent: "#1e37fc", match: /doubao|seed-?oss|seed\d/i },
  { name: "Skywork", logo: skyworkLogo, mono: false, accent: "#4d5eff", match: /skywork/i },
];

export function modelBrand(id: string): ModelBrand | null {
  const found = BRANDS.find(b => b.match.test(id));
  return found ? { name: found.name, logo: url(found.logo), mono: found.mono, accent: found.accent } : null;
}

/** Size and precision read from the id: "Cyber-Frost-35B-FP8" → 35B, FP8. */
export function modelSize(id: string) {
  return id.match(/(?:^|[-_\s])(\d+(?:\.\d+)?)\s?([BM])(?=$|[-_\s(])/i)?.slice(1, 3).join("").toUpperCase() ?? null;
}

export function modelPrecision(id: string) {
  return id.match(/\b(NVFP4|MXFP4|FP8|FP16|BF16|INT4|INT8|AWQ|GPTQ|GGUF|Q\d_K_[MS]|Q8_0)\b/i)?.[1].toUpperCase() ?? null;
}
