# Cloud Music Assistant backend starter

ဤ project သည် Android Music App အတွက် Cloud MVP backend အစဖြစ်သည်။ အသံဖိုင်၊ စာသား၊ တူရိယာနှင့် style ကို upload လုပ်ပြီး asynchronous job အဖြစ် audio analysis → chord arrangement → MIDI render → vocal mix pipeline ဖြင့် ဆောင်ရွက်ရန် ဖန်တီးထားသည်။

`ARCHITECTURE.md` တွင် production Cloud architecture နှင့် worker ခွဲခြားပုံ ပါသည်။

## လက်ရှိ starter တွင် ပါဝင်သည်

- FastAPI upload endpoint
- Job status/progress endpoint
- Local file storage
- librosa ဖြင့် duration/BPM/chroma key analysis
- Lyrics ထဲမှ chord token ခွဲထုတ်ခြင်း
- Piano/Guitar MIDI chord arrangement
- Result download endpoint
- Celery/Redis worker အတွက် optional entrypoint
- FluidSynth/ licensed SoundFont ထည့်ရန် renderer boundary

## လုံခြုံရေးနှင့် production မှတ်ချက်

- Upload size limit, authentication, rate limit, virus scan နှင့် object-storage signed URLs ကို production မတင်မီ ထည့်ရမည်။
- User အသံကို HTTPS ဖြင့်သာ upload/download လုပ်ရမည်။
- Commercial instrument samples ကို license မရှိဘဲ server တွင် မသုံးရ။
