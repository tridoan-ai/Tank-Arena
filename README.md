# Tank Combat — LLM Arena

Game bắn xe tăng thời gian thực bằng Python. Cấu hình hiện tại có 5 xe trên một trong 5 bản đồ 48×32. Có thể chạy agent giả lập để kiểm tra game, cho người điều khiển một xe, hoặc so sánh 5 model qua OpenRouter.

![Cửa sổ game](assets/previews/game_window.png)

## Cài đặt

Yêu cầu Python 3.12 trở lên. Từ thư mục project:

```bash
uv venv --python 3.12
uv pip install --python .venv/bin/python -e '.[test]'
```

Nếu không dùng `uv`, tạo virtual environment bằng `python3.12 -m venv .venv` rồi chạy `.venv/bin/pip install -e '.[test]'`.

## Chạy

```bash
# 5 agent giả lập, mở cửa sổ 3D
.venv/bin/python -m tank_combat.main --mode fake

# Chơi xe agent_01 với 4 agent giả lập
.venv/bin/python -m tank_combat.main --mode human

# Trận giả lập không mở cửa sổ, in thống kê JSON
.venv/bin/python -m tank_combat.main --headless --mode fake --map central_fortress --seed 12

# Benchmark: 5 bản đồ, hoặc 50 trận với 10 phép xoay vị trí spawn/bản đồ
.venv/bin/python -m tank_combat.main --headless --mode fake --benchmark quick
.venv/bin/python -m tank_combat.main --headless --mode fake --benchmark full
```

`--duration 30` đổi thời lượng tối đa của trận; `--fake-delay 0.5` mô phỏng agent trả lời chậm. Mỗi trận mới, kể cả khi nhấn `R` hoặc đổi bản đồ, sẽ chọn ngẫu nhiên vùng spawn và ô spawn cho từng agent. Truyền `--seed 12` nếu muốn lặp lại đúng bố trí cũ để debug; benchmark dùng cùng seed trong một lượt để so sánh công bằng.

Trong cửa sổ: `P` tạm dừng, `R` chơi lại, `1`–`5` đổi bản đồ, `Esc` thoát. Ở chế độ `human`, các phím mũi tên điều khiển hướng di chuyển, `I/J/K/L` hướng nòng, `Space` bắn.

Khi trận kết thúc, cửa sổ hiện người thắng và bảng xếp hạng. Thứ tự dựa trên thời gian sống, sau đó là sát thương gây ra; xe còn sống được xếp trên xe bị hạ nếu cùng thời điểm. Nhấn `R` để bắt đầu trận mới.

## Dùng OpenRouter

Năm trường `model` trong [config.yaml](config.yaml) đã được điền bằng slug OpenRouter. Tạo file `.env` ở thư mục gốc với nội dung:

```dotenv
OPENROUTER_API_KEY=your-key
```

Sau đó chạy:

```bash
.venv/bin/python -m tank_combat.main --mode live
```

Có thể dùng biến môi trường `OPENROUTER_API_KEY` trực tiếp; biến môi trường có sẵn được ưu tiên hơn `.env`. Để benchmark 5 model thật, dùng `--headless --mode live --benchmark quick` hoặc `full`. Mỗi lời gọi có timeout `request_timeout_s` trong config. Live mode sẽ báo lỗi rõ nếu còn thiếu model hoặc key.

## Cách agent giao tiếp với game

Các luật tĩnh từ `config.yaml` và bản đồ (kích thước, hàng rào, tốc độ, cooldown) được gửi vào system prompt. Mỗi lần quyết định, agent nhận một observation JSON gồm `observed_at_ms`, trạng thái xe mình, 4 xe đối thủ, các viên đạn với vị trí và vector vận tốc, cộng 4 mốc vị trí trước đó cách nhau khoảng 200 ms. Như vậy input tương đương **5 trạng thái gần nhất** mà không mang toàn bộ lịch sử trận đấu.

Agent trả một JSON array gồm đúng `plan_steps` action. Ví dụ khi `plan_steps: 2`:

```json
[{"move":[1,0],"aim":[0.8,-0.6],"fire":true,"shots":3},{"move":[0,1],"aim":[1,0],"fire":false,"shots":0}]
```

Mỗi action kéo dài `step_duration_s` giây (một số nguyên tick vật lý). Kế hoạch bắt đầu khi phản hồi đến; phản hồi kế tiếp được giữ chờ cho đến khi toàn bộ `plan_steps` của kế hoạch hiện tại đã chạy xong. Khi kế hoạch hết trước phản hồi kế tiếp, xe giữ lệnh di chuyển và hướng ngắm cuối cùng. `shots` là số viên trong một loạt, từ 1 đến `max_shots_per_step` khi `fire: true`, hoặc 0 khi `fire: false`. Các viên trong loạt được bắn rải đều trong một step; `fire_cooldown_s` áp dụng giữa hai loạt, không chặn từng viên cùng loạt. `move` và `aim` là vector liên tục, không phải số ô hay lệnh đi một đơn vị. Agent có thể trả về bất kỳ cặp số thực hữu hạn nào như `aim:[3,1]`, tương ứng góc bắn khoảng 18,4° xuống dưới so với trục +X. Game chuẩn hóa `aim` rồi nhân với `bullet_speed`; mỗi tick dùng vận tốc đó để cập nhật vị trí đạn. `move` được chuẩn hóa rồi nhân với `tank_speed`.

`rewards` và `requirements` trong `config.yaml` là các feature flag có `name`, `enabled`, `prompt_enabled`, `prompt_disabled`. Prompt gửi agent chứa đúng đoạn tương ứng với trạng thái từng flag. Reward `live` mặc định bật và được xét trước `kill`; khi cùng thời gian sống, agent nhiều kill hơn xếp trên. Có thể tắt từng reward để thử tiêu chí khác. `requirements` hiện điều khiển nội dung prompt, chưa có bộ kiểm tra thực thi riêng.

Xe tăng không thể đi xuyên tường hoặc rìa bản đồ. Đạn giữ nguyên hướng từ lúc bắn, bay thẳng và biến mất khi chạm xe khác, tường, xác xe hoặc ra khỏi bản đồ. Xe bị phá hủy vẫn nằm trên bản đồ, bốc khói và chặn xe lẫn đạn; đạn trúng xác xe không gây thêm sát thương. Va chạm tạo tia lửa, còn mỗi lần tank mất HP hiện `♥ -1` bật lên rồi rơi xuống. Mesh bản đồ được đặt cùng tọa độ với tường vật lý trong JSON.

Mỗi agent có một request riêng chạy song song. Thế giới vẫn cập nhật khi model đang suy nghĩ; hành động trả về được áp dụng lên **state hiện tại lúc nhận**, và vector di chuyển cũ được giữ cho tới phản hồi kế tiếp. Game không gửi thêm request cho một agent khi request trước còn chạy. HUD hiển thị latency gần nhất và trạng thái `THINK`/`READY`.

## Kết quả

Mỗi trận ghi một file JSONL trong `results/` gồm tick, action, phản hồi agent, độ trễ, token usage, chi phí OpenRouter nếu API trả về, hit và kết thúc. Lệnh headless in winner, thời gian sống của từng xe, damage, latency median/p95, số lời gọi, lỗi, tổng token và cost. [results.py](src/tank_combat/results.py) có hàm `replay_match` để tái tạo simulation từ log. API key được lọc khỏi các event trước khi ghi.

Để xem lại một trận từ trace mà không gọi OpenRouter, truyền đường dẫn file JSONL:

```bash
.venv/bin/python -m tank_combat.main --replay results/<ten-trace>.jsonl
```

Trong cửa sổ replay, `P` tạm dừng, `R` xem lại từ đầu, `Esc` thoát. Để xuất MP4 1280×720 (cần cài `ffmpeg`):

```bash
.venv/bin/python -m tank_combat.main --replay results/<ten-trace>.jsonl --export-video results/replay.mp4
# Tùy chọn: --fps 24 (mặc định 30)
```

Video chạy theo thời gian trận đấu và giữ màn hình kết quả thêm 2 giây. Trace mới lưu cả thông số vật lý để replay vẫn dùng đúng luật lúc trận được ghi. Trace cũ vẫn xem được bằng `config.yaml` hiện tại; nếu luật hoặc mã vật lý đã thay đổi từ lúc ghi, diễn biến tái tạo có thể khác trận gốc.

Trace còn ghi event `request` với observation đầy đủ và `request_id`; event `reply` và `action` dùng cùng ID để đối chiếu model đã thấy gì, trả lời gì và game đã áp dụng gì. Request còn chờ lúc trận đóng có event `request_cancelled`. Trong cửa sổ, hàng agent hiển thị `ERR` kèm lỗi gần nhất nếu phản hồi thất bại. Các file JSONL có thể chứa trạng thái trận và nguyên văn phản hồi model.

Mỗi lần đạn biến mất, trace ghi `bullet_destroyed` với `reason` là `tank`, `wall`, `wreck` hoặc `map_edge` cùng `bullet_id` và vị trí. Thư mục `results/` và file `.env` đã được đưa vào `.gitignore`; có thể dùng [.env.example](.env.example) làm mẫu cấu hình key.

Nguồn asset, bản đồ và 10 màu xe ở [assets/README.md](assets/README.md). Chạy kiểm thử bằng `.venv/bin/python -m pytest -q`.
