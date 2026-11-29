import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypeScript from "eslint-config-next/typescript";

const config = [
  ...nextVitals,
  ...nextTypeScript,
  { ignores: [".next/**", "backend/**", "artifacts/**", "next-env.d.ts", "playwright-report/**", "test-results/**"] },
];

export default config;
