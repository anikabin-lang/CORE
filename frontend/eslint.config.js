import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "coverage", "public", "src/api/schema.d.ts", "eslint.config.js"] },
  js.configs.recommended,
  ...tseslint.configs.recommendedTypeChecked,
  {
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      globals: globals.browser,
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "@typescript-eslint/consistent-type-imports": "error",
      "@typescript-eslint/no-floating-promises": "error",
    },
  },
  {
    // No function in the app may grow past 20 branches; tests are exempt.
    files: ["src/**/*.{ts,tsx}"],
    // The 3D overview's procedural scene builders (and the halftone footer's draw loop)
    // lay out geometry step by step; splitting them would scatter one model across
    // many functions, so they are exempt. They load only on the public overview.
    ignores: [
      "src/**/*.test.{ts,tsx}",
      "src/test/**",
      "src/features/overview/scene/**",
      "src/components/ui/HalftoneWordmarkFooter.tsx",
    ],
    rules: { complexity: ["error", 20] },
  },
);
