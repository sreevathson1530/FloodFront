# FloodFront hackathon demo script (about 5 minutes)

We have no live camera at a Hyderabad hotspot. So the demo shows the parts
that really work: the camera water detector, live rainfall, and the review
queue. Then it shows our honest finding about rainfall data.

## Before you go on stage (do this the night before and again 30 min before)

1. Double-click `outputs\Run-FloodFront-Live.cmd`. The page opens at
   http://127.0.0.1:8765. Check that rainfall numbers appear (needs internet).
2. Have ready on a phone or second screen: 3-4 flooded-road photos or a
   flooded-street video (search "Hyderabad waterlogging" on YouTube, or use the
   Hindu photo story linked in `floodfront_risk/weak_data`). Also one dry-road
   photo.
3. Put 2-3 photos in a folder on the laptop for the **Try a photo locally**
   button (`outputs\example_road.jpg` already works: 39% water. It is held-out photo
   image_294 from the public Roadway Flooding dataset, CC BY 4.0).
4. Plan B if Wi-Fi fails: the camera part still works offline. Only rainfall
   needs internet.

## Live demo, step by step

**1. The problem (30 s).** "Hyderabad roads and underpasses flood within
minutes in a cloudburst. Teams can't watch every hotspot, so they need to
know which site to check first."

**2. Camera sees water (90 s). This is the strongest part.**
- Click **Start laptop camera**. Point it at the dry floor or desk: the page
  shows about 0% water, "Keep monitoring".
- Hold a phone/tablet showing a flooded street in front of the camera. Move
  the yellow line so the road is below it. Within a few seconds the blue
  overlay appears and the recommendation turns to **Review camera evidence**.
- Say: "This is a SegFormer model we fine-tuned. On 66 held-out flood photos
  it marks water with 91.8% IoU, 96% precision, 95% recall. We re-ran that test
  ourselves tonight. It also gave zero false alarms on 9 dry road photos. It
  takes about 0.2 s per frame on a laptop CPU."
- Stand in front of the camera (or show a photo with people in water). Orange
  boxes appear around the people, and the page says how many are in the road
  area. Say: "Sites with people standing in flood water go to the top of the
  list. The people counter is our teammate's NEXTRAF model, now running inside
  FloodFront."
- Backup: **Try a photo locally** with `outputs\example_road.jpg`.
- Optional prop: a tray of water on a printed road photo, filmed from above.

**3. Pick a real Hyderabad hotspot (60 s).**
- In **Reported Hyderabad waterlogging spot**, choose *Ameerpet* or *Shaikpet*.
  The page fills in the location and fetches live rainfall for it.
- Say: "These 18 places come from real 2026 public waterlogging reports. The
  rain watch fires above 20 mm an hour. That is a prototype threshold."

**4. The honest finding (60 s). Judges like this.**
- "We tried to train a flood predictor from those 20 reports plus archived
  weather-model rainfall. For almost every report, the weather model showed
  under 2 mm of rain for the whole day. It simply missed the cloudbursts. So
  a forecast-only model can't predict these floods. A 20 mm rain rule would
  have caught none of them."
- "That's why FloodFront uses the camera as the main evidence. The next step
  is rain-gauge history (Telangana has gauges) plus verified flood times from
  HYDRAA or IIT Hyderabad. Our training pipeline is ready and checks for data
  leaks."
- If asked, run `outputs\Run-FloodFront-Live-WeakModel.cmd` to show the
  weak-label model's score. The page says it is unvalidated and the score is
  not a probability.

**4b. Show the training pipeline working (optional, 45 s).**
- Run `outputs\Run-FloodFront-Live-SimulatedModel.cmd`. The page says
  "SIMULATED-data pipeline model".
- Say: "With no verified Hyderabad flood records, we checked that the pipeline
  works using real Telangana gauge rain and flood labels made by a simple
  drainage rule. That only shows the pipeline works. When HYDRAA or IIT
  Hyderabad data arrives, we drop it in and retrain in seconds."
- Also good: "We ran the camera on 22 real Hyderabad flood photos from 2026.
  It flagged 17. The 5 it missed were all dark night-time videos, so night
  vision is our next test."

**5. How it scales (30 s).** "Many cameras send frames to one backend, which
ranks every site for a human check. `INTEGRATION.md` has the HTTPS and access
token plan."

## Never say

- "95% accurate at predicting floods." The 91.8%/96%/95% numbers are pixel
  water detection on public photos, not flood prediction.
- "Our model predicts Hyderabad floods." It doesn't yet.
- Any number from the simulated model as if it were real accuracy.
- The weak model's 100% holdout score. That is an artefact of how the clear
  hours were picked (see the training report warnings).
