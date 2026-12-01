-- Finite one-transmitter real-ADC capture configuration for IWR6843AOP.
-- API ordering follows TI's supplied DataCaptureDemo_xWR.lua.
-- The internal test source is explicitly disabled. No frames start here.
local function checked(label, status)
    WriteToLog(label .. " status=" .. tostring(status) .. "\n", status == 0 and "green" or "red")
    if status ~= 0 then error(label .. " failed: " .. tostring(status)) end
end
checked("RF enable", ar1.RfEnable())
checked("One TX four RX complex 16-bit ADC", ar1.ChanNAdcConfig(1,0,0,1,1,1,1,2,1,0))
checked("Regular power mode", ar1.LPModConfig(0,0))
checked("RF initialization", ar1.RfInit())
RSTD.Sleep(1000)
checked("ADC LVDS data path", ar1.DataPathConfig(1,1,0))
checked("LVDS clock", ar1.LvdsClkConfig(1,1))
checked("Two LVDS lanes", ar1.LVDSLaneConfig(0,1,1,0,0,1,0,0))
-- Start 60.25 GHz; slope 120 MHz/us; ramp ends at 30 us -> 63.85 GHz.
-- 256 ADC samples at 10 Msps, ADC starts at 4 us -> ends at 29.6 us.
checked("Short-range profile", ar1.ProfileConfig(0,60.25,100,4,30,3,3,3,0,0,0,120,0,256,10000,0,131072,30))
checked("Single transmitter chirp", ar1.ChirpConfig(0,0,0,0,0,0,0,1,0,0))
checked("Eight frames of 32 chirps", ar1.FrameConfig(0,0,8,32,50,0,0,1))
-- FrameConfig can reapply the GUI's test-source state; disable again afterward.
local testSourceStatus = ar1.DisableTestSource(0)
if testSourceStatus ~= 0 and testSourceStatus ~= -1 then error("Test-source disable failed") end
WriteToLog("Radar-only configuration ready (DCA configured separately via TI CLI). Frames not started.\n", "green")
