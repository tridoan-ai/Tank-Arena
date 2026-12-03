# Tank Combat assets

Bộ asset low-poly cho 10 tank trên 5 bản đồ 48×32, được dùng bởi game Python ở thư mục gốc.

## Tệp

- `maps/*.json`: kích thước, vùng spawn và các đoạn rào theo ô. Tọa độ ô bắt đầu từ `(0,0)` ở góc trên trái; `+X` sang phải, `+Y` xuống dưới. Hai đầu đoạn rào đều được tính.
- `maps/*.obj`: mesh sàn và rào; vùng spawn chỉ nằm trong JSON, không hiển thị trong game. Mỗi OBJ có MTL cùng basename để bộ nạp OBJ của engine nhận đúng màu. Trong mesh, `+Z` hướng lên; tâm ô `(x,y)` nằm tại `(x+0.5,y+0.5,0)`.
- `models/tank_*_body.obj` và `models/tank_*_turret.obj`: thân/nòng riêng để xoay độc lập; cùng gốc tọa độ, hướng tiến là `+X`. Có 10 bộ tank màu riêng (`agent_01` đến `agent_10`) dựa trên ba dáng Scout/Standard/Heavy; mọi xe dùng cùng chỉ số gameplay và collider.
- `models/bullet.obj`, `fence_panel.obj`, `floor_tile.obj`: vật thể mô-đun.
- `previews/*.svg` và `previews/*.png`: ảnh xem nhanh bản đồ và model; A–J là vùng spawn 3×3, không phải vị trí cố định.
- `previews/maps_overview.png` và `previews/models_overview.png`: hai hình tổng quan của toàn bộ asset.
- `previews/game_window.png`: ảnh chụp cửa sổ game khi 10 agent giả lập đang chơi.

## Spawn

Mỗi trận chọn ngẫu nhiên một ô đi được trong mỗi vùng 3×3, cách tâm rào tối thiểu một ô và cách các spawn khác tối thiểu 9 ô. Hoán đổi agent giữa A–J qua các trận để giảm lợi thế vị trí.

Rào chặn tank và đạn. Bullet biến mất khi chạm rào. Các mesh chỉ là phần nhìn; `maps/*.json` là nguồn dữ liệu vị trí rào cho game sau này.

## Màu agent

`agent_01` Cyan #00C2D1, `agent_02` Orange #FF6B35, `agent_03` Yellow #FFD23F, `agent_04` Violet #8B5CF6, `agent_05` Lime #5BE37D, `agent_06` Pink #FF4FA3, `agent_07` Blue #4D96FF, `agent_08` Red #E85D5D, `agent_09` Sand #D2A679, `agent_10` Ivory #F5F5F0. Màu vùng spawn A–J trên preview chỉ giúp phân biệt vùng; agent được hoán đổi giữa các vùng qua các trận.
