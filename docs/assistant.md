# MineralIQ assistant

The frontend sends questions and page context to `POST /assistant/answer`. The API plans a bounded read-only evidence query and sends an evidence event before asking a private server inference service to generate a response. The browser does not download or execute a language model. Responses retain links to records and coverage notices; server failures leave retrieved evidence visible.

The API checks that citation identifiers exist in the supplied evidence and that numeric strings occur in the supplied context. These checks do not prove the answer is factually supported. Source content is untrusted. Chat messages remain in the browser session and are not stored by the application.

The default inference candidate and its deployment configuration are documented in [server inference](server_inference.md). The Qwen model and the 40-question evidence benchmark have not yet been run or independently reviewed. Treat generated answers as unvalidated and inspect the cited records.

Earlier versions offered optional browser-based SmolLM2 and experimental NCM modes. Those modes have been removed from the shipped interface and the browser inference dependency is no longer bundled.
