# All settings

All are optional. They go in the file `.env` in Dhwani's folder. The setup makes this file; without the setup, copy [.env.example](../.env.example) to `.env`.
Change what you need, then run the setup again. On macOS, run `docker compose up -d` instead; without Docker, start Dhwani again.

| Name | Works with | Meaning |
|---|---|---|
| `DHWANI_PASSWORD` | Both | Ask for this password, with any username |
| `WHISPER_MODEL` | Both | Speech model. Default: `small` with Docker, `large-v3-turbo` with a graphics card or without Docker |
| `OLLAMA_URL` | Both | Address of Ollama, for **Ask AI** playlists |
| `DHWANI_SEARCH_KEY` | Both | Brave Search key, to find unknown songs by their lyrics |
| `DHWANI_UPDATE_CHECK` | Both | `0` stops asking GitHub about once a day if there is a new version |
| `DHWANI_SONGS` | Docker | Your music folder. Default: `songs` |
| `DHWANI_HOST` | Docker | This computer's Wi-Fi address, for phones |
| `DHWANI_HTTP_PORT`, `DHWANI_HTTPS_PORT` | Docker | Ports. Default: `8000` and `8443` |
| `HF_TOKEN` | Docker with an NVIDIA card | Hugging Face token, for the best lyrics |
| `DHWANI_SONGS_DIR` | Without Docker | Your music folder. Default: `songs` |
| `DHWANI_DB` | Without Docker | Library database. Default: `dhwani.db` |
| `DHWANI_INDIC_DIR` | Without Docker | Folder of the lyrics models. Default: `lyrics-models` |
| `DHWANI_METADATA_JSON` | Without Docker | List with clean titles and cover ids. Default: `Downloads\youtube_urls.json` |
| `OLLAMA_MODEL` | Without Docker | Default: `llama3.1:8b` |
| `WHISPER_LYRICS_MODEL` | Without Docker | Model that writes lyrics on an NVIDIA card. Default: `large-v3` (3 GB) |
| `WHISPER_FALLBACK_LANGUAGES` | Without Docker | Tried when a name isn't recognised in English. Default: `te,hi` |
