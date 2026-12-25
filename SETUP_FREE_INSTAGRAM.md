# 100% Free Automatic Instagram Upload Setup Guide (₹0 Cost)

Is guide se aap ek baar **15–20 minute** setup karke is agent ko **puri tarah automatic** chala sakte ho — bina PC on rakhe, **bilkul free**.

---

## Step 1: Free Gemini API Key (Best Viral Hindi/Hinglish Scripts)
1. Jao: https://aistudio.google.com/apikey
2. Google account se login karo → **Create API Key** (credit card nahi lagta!)
3. Copy karke save karo as `GEMINI_API_KEY`.

*(Optional backup: https://console.groq.com/keys se free `GROQ_API_KEY` bhi le sakte ho.)*

---

## Step 2: Free Cloudinary Account (Temporary HTTPS Video Hosting)
Instagram Graph API ko video URL chahiye hota hai — Cloudinary ka free plan iske liye perfect hai. Upload ke turant baad hamara agent video **auto-delete** kar deta hai, toh space kabhi full nahi hoti.

1. Sign up (free): https://cloudinary.com/
2. Dashboard par ye 3 values copy karo:
   - `CLOUDINARY_CLOUD_NAME`
   - `CLOUDINARY_API_KEY`
   - `CLOUDINARY_API_SECRET`

---

## Step 3: Official Free Instagram Graph API (Ban-Safe Auto Upload)
> **Note:** Kabhi bhi password-based unofficial Instagram bots use mat karo (account ban ho sakta hai). Official Meta Graph API **100% free aur safe** hai.

1. **Instagram Account ko Professional banao:**
   - Instagram App → Settings → Account type and tools → **Switch to Professional Account** → **Creator** ya **Business** select karo.
2. **Ek Free Facebook Page banao aur IG se link karo:**
   - Facebook par ek Page banao → Page Settings → Linked Accounts → **Instagram** connect karo.
3. **Meta Developer App banao (Free):**
   - Jao: https://developers.facebook.com/apps/
   - **Create App** → Use case: **Other** → App type: **Business**
   - App mein **Instagram Graph API** product add karo.
4. **Permissions ke saath Long-Lived Token lo:**
   - Jao: https://developers.facebook.com/tools/explorer/
   - Apna App select karo aur ye permissions tick karo:
     - `instagram_basic`
     - `instagram_content_publish`
     - `pages_show_list`
     - `pages_read_engagement`
   - **Generate Access Token** → phir Access Token Debugger se **Extend Access Token** click karke **60-day long-lived token** bana lo (ye aapka `IG_ACCESS_TOKEN` hai).
   - *(Tip: Permanent System User Token chahiye toh Meta Business Manager → Users → System Users se never-expiring token generate kar sakte ho!)*
5. **Apna `IG_USER_ID` nikalo:**
   - Graph API Explorer mein run karo:
     `GET /me/accounts?fields=name,instagram_business_account`
   - Output mein `instagram_business_account.id` jo mile wahi aapka `IG_USER_ID` hai.

---

## Step 4: GitHub Actions se 100% FREE Daily Auto-Upload
1. Is folder ko ek **GitHub Repository** par push karo.
   - *(Public repo mein GitHub Actions unlimited free minutes deta hai! Private repo mein 2,000 min/month free milte hain — roz 2 Reels ke liye kaafi hai.)*
2. GitHub Repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret** mein ye add karo:
   - `GEMINI_API_KEY`
   - `CLOUDINARY_CLOUD_NAME`
   - `CLOUDINARY_API_KEY`
   - `CLOUDINARY_API_SECRET`
   - `IG_USER_ID`
   - `IG_ACCESS_TOKEN`
   - *(Optional)* `CHANNEL_NAME`, `CHANNEL_HANDLE`, `TTS_VOICE` (`hi-IN-MadhurNeural` ya `hi-IN-SwaraNeural`)
3. **Actions** tab mein jaao → **Daily Instagram History+News Reel Agent** → **Enable workflow**.
4. Test karne ke liye **Run workflow** dabao (`upload: false` pehle dry-run ke liye, phir `upload: true` live post ke liye!).

Ab roz **10:00 AM IST** aur **6:30 PM IST** par agent khud:
- Trending History + News dhundhega
- Research karega
- Hindi voiceover + Hinglish captions likhega
- 2D + 2.5D Mix Reel video render karega
- Aur seedha aapke Instagram par upload kar dega!
