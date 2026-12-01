-- SYNTHETIC DIAGNOSTIC ONLY. Enables the IWR6843 internal test source so a known
-- pattern travels the same LVDS -> DCA1000 path. Output is NOT
-- radar data and must never be plotted or reported as a scan. Run testsource-off.lua after.
-- Test-source parameters copied from TI DataCaptureDemo_xWR.lua. Does NOT start frames.
local reportPath = (RADAR_LOG_DIR or ".") .. "/testsource-on.txt"
local report = assert(io.open(reportPath, "w"))
local function log(message)
    report:write(os.date("%Y-%m-%d %H:%M:%S ") .. message .. "\n")
    report:flush()
    WriteToLog(message .. "\n", "green")
end
local function checked(label, status)
    log(label .. " status=" .. tostring(status))
    if status ~= 0 then error(label .. " failed: " .. tostring(status)) end
end
local ok, err = pcall(function()
    -- FrameConfig re-applies the GUI test-source state, so enable the source AFTER it.
    checked("FrameConfig 8 frames x 32 chirps @ 50 ms", ar1.FrameConfig(0,0,8,32,50,0,0,1))
    checked("SetTestSource (TI sample values)", ar1.SetTestSource(4, 3, 0, 0, 0, 0, -327, 0, -327, 327, 327, 327, -2.5, 327, 327, 0, 0, 0, 0, -327, 0, -327,
                      327, 327, 327, -95, 0, 0, 0.5, 0, 1, 0, 1.5, 0, 0, 0, 0, 0, 0, 0))
    checked("EnableTestSource(1) -- SYNTHETIC SOURCE ON", ar1.EnableTestSource(1))
    log("SYNTHETIC TEST SOURCE ENABLED. Frames NOT started. Restore with testsource-off.lua.")
end)
if not ok then log("FAILED: " .. tostring(err)) end
report:close()
if not ok then error(err) end
