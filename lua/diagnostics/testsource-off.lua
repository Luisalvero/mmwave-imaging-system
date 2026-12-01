-- Restores the real ADC path after a synthetic test-source diagnostic.
local reportPath = (RADAR_LOG_DIR or ".") .. "/testsource-off.txt"
local report = assert(io.open(reportPath, "w"))
local function log(message)
    report:write(os.date("%Y-%m-%d %H:%M:%S ") .. message .. "\n")
    report:flush()
    WriteToLog(message .. "\n", "green")
end
local status = ar1.DisableTestSource(0)
log("DisableTestSource(0) status=" .. tostring(status) .. " (0 = disabled now, -1 = was already disabled)")
report:close()
if status ~= 0 and status ~= -1 then error("Test-source disable failed: " .. tostring(status)) end
