# Ambient Listening POC: Databricks App (Streamlit)

Record or upload a doctor–patient conversation, convert it to text with Whisper, flag words to
double-check (including misheard drug names), and save the transcript to a Delta table.

**Synthetic or role-played conversations only. Never record real patients.**

## Files
| File | Purpose |
|---|---|
| `app.py` | The Streamlit app |
| `app.yaml` | How Databricks starts the app, and which SQL warehouse it uses |
| `requirements.txt` | Python packages |

## Deploy on Databricks Free Edition
1. **Get the files into your workspace.** Either pull this branch in your Databricks Git folder,
   or create a folder (Workspace → Create → Folder) and add the three files with Create → File.
2. **Create the app:** Compute → Apps → Create app → Create a custom app. Name it, for example,
   `ambient-poc`.
3. **Add the SQL warehouse:** in the app's configuration, Add resource → SQL warehouse → pick your
   Serverless Starter Warehouse → permission **Can use** → resource key **`sql-warehouse`**.
4. **Deploy:** Deploy → choose the folder that contains `app.py`.
5. **Give the app access to the tables.** Copy the app's service principal ID from the app's
   Authorization tab, then run in the SQL editor (replace the ID):
   ```sql
   GRANT USE CATALOG ON CATALOG workspace TO `<app-service-principal-id>`;
   GRANT USE SCHEMA, CREATE TABLE, SELECT, MODIFY ON SCHEMA workspace.ambient TO `<app-service-principal-id>`;
   ```
6. Open the app URL. The first transcription downloads the Whisper model (about 1 minute).

## Notes
- The browser asks for microphone permission the first time you record.
- PyAV is switched off in `app.py` because it crashes on some ARM compute; audio is decoded with
  `miniaudio` instead.
- Transcripts are saved to `workspace.ambient.app_transcripts` (change with `AMBIENT_TABLE` in
  `app.yaml`). The Saved visits tab can also play the notebook POC's `POC001` audio.
