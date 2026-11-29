# Third-party notices

Dictator itself is under the MIT licence (`LICENSE`). This file lists the work by others that Dictator includes,
installs or downloads, and the licence each comes under. It is a record, not legal advice.

## Included in this folder

| What | Where | Licence |
|---|---|---|
| onnx-asr 0.12.0 (Ilya Stupakov) | `vendor\onnx_asr`, `vendor\bin\onnx-asr.exe` | MIT (`vendor\onnx_asr-0.12.0.dist-info\licenses\LICENSE`) |

## Installed by `requirements.txt` (each package carries its own licence files)

| Package | Licence |
|---|---|
| numpy | BSD-3-Clause |
| sounddevice (bundles the PortAudio library) | MIT (PortAudio: MIT-style) |
| Pillow | MIT-CMU (HPND) |
| onnxruntime | MIT |
| huggingface_hub | Apache-2.0 |
| av (PyAV) | BSD-3-Clause. Its wheels bundle FFmpeg libraries, which are LGPL or GPL depending on how they were built: see the `av` package's own licence files |
| faster-whisper | MIT (pulls ctranslate2, MIT, and tokenizers, Apache-2.0) |

## Downloaded on first local use (from Hugging Face, into the person's own cache)

| Model | Source | Licence |
|---|---|---|
| NVIDIA Parakeet TDT 0.6B v3, ONNX conversion | `istupakov/parakeet-tdt-0.6b-v3-onnx` (from `nvidia/parakeet-tdt-0.6b-v3`) | CC-BY-4.0: attribution to NVIDIA required |
| Whisper (only if the person picks it) | faster-whisper's CTranslate2 conversions of OpenAI Whisper | MIT |

## Online engines (the person's own accounts; nothing is bundled)

Groq (Whisper large-v3 / turbo, open-weight clean-up models) and Cloudflare Workers AI (Deepgram Nova-3, Whisper,
Meta Llama 3.3) are used through the person's own key and account, under those services' own terms. Llama 3.3 is
under the Llama 3.3 Community License.
