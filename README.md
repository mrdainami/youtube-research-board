# Research Board

Find YouTube videos that beat a creator’s typical views, study their openings, and keep the ideas you want to borrow. The HTML board and your agent share one local workspace.

## Open it

Unzip the folder and open it in a local coding agent. Say **“Set up my research system.”** When you come back, say **“Open my research board.”** Your agent opens the board for you. You enter your Decodo key in Settings when you want to fetch live data. Any agent with filesystem and terminal access can read [SKILL.md](SKILL.md). Claude Code also has project commands for the four workflows.

Or open a terminal in this folder and run:

```sh
python3 research.py setup
```

Use Python 3.9 or newer. On Windows use `py -3 research.py setup`. Setup opens the board in your browser. For manual launch, add --no-open and open the private link printed in that terminal. Keep the terminal open while using the board. To return later, use `python3 research.py board`.

1. Click **Connect Decodo**. Get your **Web Data API** key from the [Decodo dashboard](https://dashboard.decodo.com/), then enter it in Settings. Your first live request tests the key.
2. Enter your YouTube handle in **My channel**. Explore My videos, then use Brand kit to research and confirm your audience, topics, formats and style. Ask the agent “How are my long-form videos doing?” It reads the same ranked videos as the board.
3. Search a topic in **Outliers**, or use **Watchlist → Creators** to suggest competitors. Inspect the multiplier, median, peer count and comparison method. **Add competitor** tracks the channel and evidence. **Save reference** bookmarks the video in Swipe file.
4. In Watchlist, use **View videos** to filter a creator’s imported uploads by date, title/topic, format or score. **Check for new uploads** fetches their latest videos.
5. Click **Explore ideas → Copy prompt** on a video, or start with a topic under **My ideas → Explore a new idea**. Paste the prompt into your project chat. From chat you can also ask “Give me three angles from the second outlier for my audience.”
6. Choose an angle and say what to change. The agent saves your chosen title, hook and demo in **My ideas** and gives you the link. Set a goal in **My channel → Brand kit** to guide the suggestions.
6. One-time searches stay in the search history. Use **Add topic** to include a topic in refreshes. Each refresh uses up to 40 Decodo requests. Enable **Morning refresh** in Settings if desired. It uses macOS LaunchAgents, a Linux systemd user timer, or Windows Task Scheduler. A saved key, the same workspace path and an available user scheduler are required. Timing after sleep depends on the operating system. Turn the schedule off before moving the folder.

## Reading My channel

**My videos** imports your public videos and Shorts through Decodo and shows the imported count beside the channel’s reported total. Each upload’s views are divided by the median for your other uploads of that format. Use **Performance → Outliers** for 2× or higher and **Below typical** for under 1×. Search a title, filter by format, or sort by score. The importer reads up to 12 supplemental playlist pages per sync and reports partial coverage for larger channels. The first import is enough to ask your agent what to repeat and what to try differently.

On **Outliers**, choose **Search filters** to add criteria. Click × to remove one, then **Find outliers** to run the search. **Results** switches between saved searches and the full research library. Open **Saved topics** to add, reuse or remove a topic.

## What stays on your computer

| Location | Contents |
| --- | --- |
| `data/research.sqlite` | Brand profile, watchlist, suggested creators, topic results, videos, daily view samples, captions you requested, score-at-save, notes, saved searches, selected source and editable video ideas. |
| `.env` beside `research.py` | Your Decodo Web Data API key. Settings writes this local plaintext file with owner-only permissions on macOS and Linux. A terminal can also supply DECODO_API_KEY. |
| YouTube | Original thumbnails and playback. If embedding is unavailable, use **Watch on YouTube**. |

Keep the working folder private. To share the tool, send the original release ZIP. A manually zipped working folder can include your key and research. An older configured workspace can still use its previous key. Saving a key in Settings writes the folder-local file.

The software runs locally. Live requests use your Decodo account and its current allowance. Saved research remains readable without a key. No database or credential is included in the download. See the [Web Data API docs](https://help.decodo.com/docs/web-data-api-introduction) for endpoint and plan details.

## How data reaches the board

Decodo’s **/scrape** YouTube targets supply channels, topic results, metadata and captions. **/search** broadens competitor discovery. **/map** finds channel upload links or a brand site's pages. **/crawl** provides optional website excerpts for the brand kit. All use the same server-side Bearer key. A daily refresh performs live requests. Opening the board and reading saved research are local operations.

Source reference: [YouTube targets](https://help.decodo.com/docs/web-scraping-api-youtube-targets) · [Map](https://help.decodo.com/docs/web-data-api-map-quick-start) · [Crawl](https://help.decodo.com/docs/web-data-api-crawl-quick-start).
