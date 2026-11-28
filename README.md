# CareerLensAI

CareerLensAI is a document-grounded career intelligence workspace. The current milestone is an interactive frontend mock with synthetic sample documents and answers; it does not call a backend or any live AI/storage service.

## Run the mock frontend

Requirements: Node.js 20.9 or newer and Corepack (or pnpm 12 directly).

```powershell
corepack pnpm install
corepack pnpm dev
```

Open [http://localhost:3000](http://localhost:3000).

To check the project:

```powershell
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm test
corepack pnpm build
```

The mock accepts PDF `File` objects in the current browser session. Their bytes stay local and are not parsed or sent anywhere. Synthetic PDFs power the sample fit, skill-gap, comparison and citation responses. The workspace labels simulated content; it is not evidence of real inference.
