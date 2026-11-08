# Owner setup and release live check

This is for the owner's own PC, after the offline build passes. It assumes the 1.0.0 installer from `dist/release`.

## 1. Install next to the beta

The beta owner app keeps its state in `%LOCALAPPDATA%\SiriusXPrism\state`. Prism 1.0 uses a different folder, `%LOCALAPPDATA%\SiriusX Prism`, so installing it changes nothing the beta uses. Close any running beta app first.

## 2. Count all earlier spending under one $1 total

1. Open Prism, finish the welcome steps (choose Gemini), then open **Settings → Spending limits**.
2. Under **Earlier spending**, choose **Include it in my total**. This imports the owner-app ledger Prism finds automatically: $0.41695723 across 22 dispatches.
3. Choose **Add a beta ledger file…** and pick the beta-campaign ledger:
   `D:\Data transferred\Windows_App_Migration_2026-10-02\Windows_App_Migration_2026-10-02\data\siriusx_prism\project\outputs\siriusx-beta\run\spend.sqlite3`.
   Prism copies the file and reads the copy; the archive file isn't changed.
4. The text should now read **$0.63647523 of earlier SiriusX Prism beta spending**. Importing the stale seed or the same file again adds nothing.
5. Set **Total, all time** to `1.00`, then **Save changes**. The sidebar should show about $0.64 of $1.00.

## 3. Live check: one Gemini request and one Inception request, no retries

Gemini key checks use Google's free `countTokens`. Inception keys aren't checked until the first request, so this check makes exactly two billable generations. If either request fails, stop and don't resend it. Note the error code shown in History.

**Gemini 3.8 Flash, with duplicate removal**

1. Add your Gemini key in Settings (**Check and save**). This uses Google's free token counter.
2. On Compose, choose Google Gemini / Gemini 3.8 Flash.
3. Attach `docs/live-check/policy-excerpt.txt` eight times, using **Attach files** each time. The list should show 7 exact copies.
4. Prompt: `Summarize the evidence in three bullet points. Keep the numbers and the Hindi greeting exactly.`
5. Press **Preview saving**. It's free: Google's token counter only, with nothing generated or charged.
   - If it says Prism **would remove 7 exact copies**, continue to step 6.
   - If it says the request is too large, remove one copy and preview again.
   - If it says the copies are too small, add one copy and preview again.
6. Press **Send** once.

Expected: the result says **Removed N exact copies** and shows a positive "Input saved" figure. The token beam should match the preview, and the answer keeps "50 crore", "NOT complete" and "नमस्ते". The estimated cost should be well under $0.01.

**Inception Mercury 3**

1. Add your Inception key in Settings (**Save key**).
2. Choose Inception / Mercury 3. Prompt: `In one sentence, what is a diffusion language model?`
3. Press **Send** once.

Expected: an answer marked **Sent as-is**, and an estimated cost of a fraction of a cent.

Afterwards, **Export CSV** from History and keep it with the release evidence. In the CSV, the Gemini row should have strategy `DEDUPLICATE` and the Mercury row `NO_OP`, both with status `OK`.
