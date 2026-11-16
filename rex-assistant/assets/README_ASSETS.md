# Rex wake-word assets

Rex runs without an account-specific wake-word file: on first launch it enters
fallback mode and activates with **Ctrl+Space**. The tray tooltip remains `Idle`
in either mode, and `logs/rex.log` records which mode was selected.

To enable fully local spoken wake detection:

1. Create or download a Porcupine custom keyword model for the phrase **Hey Rex**
   from Picovoice Console. Its extension must be `.ppn` and its platform must
   match the computer that runs Rex.
2. Place the file at `assets/hey_rex.ppn` (or choose another path with
   `REX_WAKE_WORD_MODEL`).
3. Set `PICOVOICE_ACCESS_KEY` in `.env`.
4. Restart Rex. It captures mono PCM at 16 kHz and configures its callback size
   from the Porcupine model's required frame length.

Do not commit `hey_rex.ppn` or `.env` if those files are proprietary or contain
credentials. Rex never uploads wake-word audio; only audio from an activated
voice turn is sent to the configured OpenAI voice service.
