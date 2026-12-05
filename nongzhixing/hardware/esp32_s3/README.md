# ESP32-S3 湿度采集

开发板通过 COM6 输出空气温度、空气相对湿度和土壤读数。Windows 上的串口程序可以把三项完整的读数发给农知行现有的设备接口。使用已安装的 MicroPython，无需重刷固件。

## 接线与第一次测量

请在断电时接线。以下 GPIO 可用于照片中的 S3-N16R8 开发板。

| 设备 | 接法 | 程序配置 |
| --- | --- | --- |
| SHT31（SHT3X-DIS） | 按丝印将 VCC 接 3V3、GND 接 GND、SDA 接 GPIO5、SCL 接 GPIO6。照片里的红线对应 GND，请以丝印为准。 | 已设置 AIR_SDA_GPIO 和 AIR_SCL_GPIO。默认 I²C 地址为 0x44。 |
| 现有的两针土壤探针 | 从继电器模块取下探针。探针一端接 GPIO4，另一端接 GND。不分正反。 | 已启用 GPIO4 的内部上拉，仅在采样时通电。先验证干、湿读数有明显差异。 |
| 另有带 AO 的土壤模块 | 按模块规格接供电和地，确认 AO 信号在 0–3.3 V 内后，把 AO 接 GPIO4。 | 设置 SOIL_USE_INTERNAL_PULLUP 为 False。 |

照片里的土壤模块只有电源、探针输入和继电器触点。蓝色继电器标为 12 VDC，供电要按模块规格选，模块供电线不能接进 ESP32 的 GPIO。只读取阈值状态时，可用与外部负载完全断开的 COM/NO 干接点，将 COM 接 ESP32 的 GND、NO 接 GPIO7，再设置 SOIL_RELAY_GPIO 为 7。闭合状态取决于模块阈值和接法，程序显示触点状态，平台上报仍需要校准过的模拟读数。

配置好 GPIO 后，在本目录临时运行一次采集。程序会循环打印，按 Ctrl+C 结束。

~~~powershell
mpremote connect COM6 run nx_sensors.py
~~~

用同一种土壤，在干、湿两种参考状态保持探针插入深度一致。各取几个稳定的 soil_raw 值，将代表值填入 SOIL_DRY 和 SOIL_WET。这样得到的是该探针与土壤条件下的相对湿度百分比。未标定时仍显示原始值。

## 串口与农知行

配置好的程序可上传为板上的 nx_sensors.py，再从板上启动程序调用 nx_sensors.main()。烧录前先备份板上现有的 main.py。板上程序持续运行时，退出 mpremote，再用串口程序连接 COM6。

~~~powershell
python serial_ingest.py --port COM6
python serial_ingest.py --port COM6 --upload --url http://127.0.0.1:8000 --once
~~~

第一条只显示读数。第二条会提示输入管理后台登记设备后获得的令牌，也可使用 NX_DEVICE_TOKEN 环境变量。把设备绑定到采集地块。地址和采集周期可按部署调整，默认 60 秒。加 --once 成功写入一条后退出，去掉可持续上报。成功时终端显示农知行环境记录编号。

## 独立传感器看板

双击本目录的「打开传感器看板.cmd」，浏览器会打开 http://127.0.0.1:8765/。开发板每 200 毫秒采集一次空气和土壤数据，并通过 COM6 发送读数，页面收到数据时立即更新最近 5 分钟的趋势。看板用 V 显示芯片校准过的探针电压。达到 ADC 量程上限时显示提示。土壤湿度百分比需要干湿两点标定。关闭看板页面后会释放串口，届时可以运行串口监控或烧录工具。

## 公网实时上报

双击「启动公网上报.cmd」后，采集程序与本地看板共享唯一的 COM6 读数入口，并每 3 秒通过 SSH 隧道向已绑定的地块上传一笔最新读数。Windows 当前用户的配置保存在 LocalAppData 的 Nongzhixing/sensor-relay 目录，设备令牌使用 Windows DPAPI 加密。窗口关闭后停止上报。
