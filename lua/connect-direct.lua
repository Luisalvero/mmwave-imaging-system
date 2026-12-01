-- Direct mode (AOP J11 on DCA J3): radar UART is the AOP's CP2105 Enhanced COM port.
-- SOP 011 (development) is set by AOP switches (S1.3 OFF, S1.4 ON, S3 OFF).
local COM_PORT = tonumber(RADAR_COM_PORT)
if not COM_PORT then error("RADAR_COM_PORT is not set; run this through scripts/Invoke-Studio.ps1 -ComPort N") end
local f = assert(io.open((RADAR_LOG_DIR or ".") .. "/connect-direct.txt", "w"))
local function log(s) f:write(os.date("%Y-%m-%d %H:%M:%S ") .. s .. "\n"); f:flush(); WriteToLog(s .. "\n", "green") end
local ok, err = pcall(function()
    log("Disconnect old UART=" .. tostring(ar1.Disconnect()))
    local status, count = ar1.GetNumberOfRadarDevicesDetected()
    log("FTDI status=" .. tostring(status) .. ", count=" .. tostring(count))
    log("60 GHz=" .. tostring(ar1.frequencyBandSelection("60G")))
    log("Chip=" .. tostring(ar1.SelectChipVersion("IWR6843")))
    log("Variant=" .. tostring(ar1.deviceVariantSelection("IWR6843")))
    local c = ar1.Connect(COM_PORT, 921600, 1000)
    log("UART connect COM" .. COM_PORT .. "=" .. tostring(c))
    if c ~= 0 then error("UART handshake failed: " .. tostring(c)) end
    -- AOP auto-detection can overwrite the selection during Connect; reapply.
    log("Post 60 GHz=" .. tostring(ar1.frequencyBandSelection("60G")))
    log("Post chip=" .. tostring(ar1.SelectChipVersion("IWR6843")))
    log("Post variant=" .. tostring(ar1.deviceVariantSelection("IWR6843")))
    log("CONNECT PASSED")
end)
if not ok then log("FAILED: " .. tostring(err)) end
f:close()
if not ok then error(err) end
