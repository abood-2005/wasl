// ESLint checks the website JavaScript for mistakes: undefined names, unused
// code, unreachable code. Its packages live in tools/js (see tools/js/package.json),
// so this folder needs no package.json and Railway keeps building it as Python.
// Run from the Wasl folder:  tools\js\node_modules\.bin\eslint.cmd frontend
import js from "./tools/js/node_modules/@eslint/js/src/index.js";
import globals from "./tools/js/node_modules/globals/index.js";

export default [
  // Libraries downloaded as they are (Chart.js), not our code.
  { ignores: ["frontend/**/*.min.js"] },
  {
    files: ["frontend/**/*.js"],
    ...js.configs.recommended,
    languageOptions: {
      ecmaVersion: 2024,
      sourceType: "module",
      globals: globals.browser
    }
  },
  {
    // A normal script, not a module: it must hide the page before anything loads.
    files: ["frontend/seller/main/auth-guard.js"],
    languageOptions: { sourceType: "script" }
  }
];