-- 3-transmitter TDM-MIMO configuration for a coarse angle picture (IWR6843AOP, 12 virtual antennas).
-- Same RF profile as configure-radar-only.lua. Chirp order per loop: TX1, TX2, TX3 (device TX0, TX1, TX2).
-- Live: 16 loops x 3 chirps x 4 RX x 256 samples x 4 B = 196,608 B per 50 ms frame (3.9 MB/s).
-- Real target only: the internal test source is disabled. Frames are NOT started here.
local function checked(label, status)
    WriteToLog(label .. " status=" .. tostring(status) .. "\n", status == 0 and "green" or "red")
    if status ~= 0 then error(label .. " failed: " .. tostring(status)) end
end
checked("RF enable", ar1.RfEnable())
checked("Three TX four RX complex 16-bit ADC", ar1.ChanNAdcConfig(1,1,1,1,1,1,1,2,1,0))
checked("Regular power mode", ar1.LPModConfig(0,0))
checked("RF initialization", ar1.RfInit())
RSTD.Sleep(1000)
checked("ADC LVDS data path", ar1.DataPathConfig(1,1,0))
checked("LVDS clock", ar1.LvdsClkConfig(1,1))
checked("Two LVDS lanes", ar1.LVDSLaneConfig(0,1,1,0,0,1,0,0))
checked("Short-range profile", ar1.ProfileConfig(0,60.25,100,4,30,3,3,3,0,0,0,120,0,256,10000,0,131072,30))
checked("Chirp 0 = TX0 (TI TX1)", ar1.ChirpConfig(0,0,0,0,0,0,0,1,0,0))
checked("Chirp 1 = TX1 (TI TX2)", ar1.ChirpConfig(1,1,0,0,0,0,0,0,1,0))
checked("Chirp 2 = TX2 (TI TX3)", ar1.ChirpConfig(2,2,0,0,0,0,0,0,0,1))
checked("live: N frames x 16 loops of 3 chirps @ 50 ms", ar1.FrameConfig(0,2,FRAMES_PLACEHOLDER,16,50,0,0,1))
local ts = ar1.DisableTestSource(0)
if ts ~= 0 and ts ~= -1 then error("Test-source disable failed") end
WriteToLog("MIMO configuration ready (test source OFF). Frames not started.\n", "green")
