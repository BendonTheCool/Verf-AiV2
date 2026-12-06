# Verif-AI

A local-first website for face-photo, video, public-link, and speech-audio screening, with a small labeled-video recognition game. Each tool has its own page. The visual classifier is the released EfficientNet-B7 detector from the DFDC competition solution by Selim Seferbekov. A local YuNet detector finds faces. Each selected video frame is scored individually, and the published confident-frame aggregation rule produces the video score. Public video-post links from YouTube, X, Instagram, Facebook, and TikTok are fetched to a temporary local copy with yt-dlp, then analyzed by the same visual model. The voice page uses a separate Wav2Vec2 audio classifier, loaded locally on first use.

## Run on Windows

```powershell
.\setup.ps1
.\start.ps1
```

Open <http://127.0.0.1:8000> after starting the server. Do not open the HTML files directly from File Explorer; the pages need the local FastAPI server. The home page links to `/video`, `/photo`, `/links`, `/voice`, and `/training`. The server binds only to this computer. Neural network inference runs on the NVIDIA GPU when CUDA is available, otherwise on CPU. Decoding and face detection use local RAM/CPU. There is no separate cloud analysis service. Uploaded and linked media are stored temporarily on this computer and removed after analysis. Link analysis requires a public video post that the source platform allows yt-dlp to fetch; private, login-required, or removed posts are not supported. Platform extractor support can change over time.

To run it visibly in the VS Code terminal, activate the environment and start Uvicorn:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

For a VS Code terminal using **Command Prompt (cmd)** instead of PowerShell:

```bat
.\.venv\Scripts\activate.bat
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Keep that terminal open while using the site; press **Ctrl+C** to stop it. Alternatively, `start.ps1` launches the server in the background. Before renaming or moving the project folder, stop the server and start it again from its new folder. `start.ps1` checks that port 8000 belongs to this project so an old server copy cannot be mistaken for the new one.

Setup installs dependencies, the CUDA 12.1 PyTorch build, and the model weights. It skips reinstalling PyTorch if the right CUDA build is already present. It needs an internet connection once to download packages and model files. Python 3.10–3.12 and PowerShell are needed when creating the environment for the first time. The web interface uses system fonts and makes no external font requests.

The public-link feature uses yt-dlp and accepts public video posts from YouTube, X, Instagram, Facebook, and TikTok. It does not use browser cookies or access private/login-required posts. YouTube extraction requires a JavaScript runtime; this project uses Deno. Install it with `winget install DenoLand.Deno`, open a new terminal, and restart Verif-AI. yt-dlp requires an external JavaScript runtime for full YouTube extraction support. Platform site changes can temporarily break link extraction. The source platform is contacted to fetch a public video; the temporary copy is deleted after analysis and no media is sent to a separate analysis service.

The voice page uses the Apache-2.0 `MelodyMachine/Deepfake-audio-detection` Wav2Vec2 classifier. Setup installs Transformers, librosa, SoundFile, and a local FFmpeg binary. The approximately 380 MB audio-model weights are fetched from Hugging Face the first time the voice tool is used and are then cached on this computer. Speech is decoded locally to mono 16 kHz and scored in four-second segments, up to four minutes. The page reports mean and peak segment signals to help short suspicious regions remain visible. This is a research screening signal, not a calibrated probability or forensic conclusion; the model can perform differently across generators, languages, noise, music, and codecs.

The recognition game uses four short sample clips copied from the existing `Real Examples` and `Fake Examples` folders. The quiz reveals the example-folder label after each guess. Practice is educational only; it is not a reliable assessment of a user's ability to identify manipulated media.

## Run with Streamlit

`streamlit_app.py` serves the same website through Streamlit: the original pages and API are mounted at `/site/`, and the Streamlit page at `/` shows them full-screen, so the site looks and works the same. To run it on this computer only:

```powershell
.\start-streamlit.ps1
```

Then open <http://127.0.0.1:8501>.

### Deploy on Streamlit Community Cloud

1. Push this folder to a GitHub repository.
2. At <https://share.streamlit.io>, choose **Create app**, pick the repository and branch `main`, and set the main file path to `streamlit_app.py`.
3. Any Python version from 3.12 to 3.14 works. `requirements.txt` picks a matching CPU-only PyTorch build on Linux (2.2.2 for 3.12, 2.14.1 for 3.13 and 3.14).
4. Deploy. The first start installs packages and downloads the face-model weights (about 270 MB) from their pinned sources and checks their SHA-256 hashes. The voice model (about 380 MB) downloads the first time someone uses the voice tool.

Differences when hosted:

- Uploaded media is processed on Streamlit's servers, not the visitor's device. A notice bar at the top says so. Temporary copies are still deleted after analysis.
- Community Cloud has no GPU. On a CPU, video scans are limited to 48 frames (Standard) or 120 frames (Thorough), and a scan can still take a few minutes.
- YouTube links need Deno, which is not available there; the other link platforms are unaffected.
- The localhost-only request check is relaxed to accept the app's public address, but uploads from other websites are still refused.

## Video sampling and interpretation

Videos can be scanned in Standard mode (up to 900 frames) or Thorough mode (up to 1,800 frames) on a CUDA GPU; without a GPU the limits are 48 and 120 frames. Videos shorter than the selected limit are checked frame by frame; longer videos are sampled evenly across their duration. Thorough mode can take longer and gives denser coverage, but it does not guarantee that every manipulation will be detected. Unselected frames are skipped efficiently during decoding. The progress bar reports the scan as it runs. Uploaded-video results list high-signal moments you can select to seek the preview; linked-video results show timestamps to review in the original post. Save report downloads a JSON file with model metadata and frame scores, but does not include the uploaded media. Photos are analyzed as one face crop. Video uploads are streamed to a temporary local file, and only one GPU inference job runs at a time.

The displayed score is the model's raw DFDC-trained signal, not a calibrated real-world probability. Benchmark performance does not guarantee performance on newer generators, transformations, codecs, or unusual lighting. A score is one clue, not proof of authenticity.

If `.uv-cache` exists in the project, it is a leftover package-download cache and can be removed after setup to reclaim space with `Remove-Item -LiteralPath .uv-cache -Recurse -Force` in PowerShell. It is safe to remove while the site is stopped; future package reinstalls may need to download files again.

The original notebook's FaceNet-embedding heuristic was a rudimentary baseline and did not identify the supplied test clip. Setup pins the published DFDC checkpoint and verifies its SHA-256 before use.
