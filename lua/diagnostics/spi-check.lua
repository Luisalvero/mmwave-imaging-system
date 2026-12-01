-- SPI-only check: power the Studio SPI session off and on again (no firmware reload, no RF).
local f = assert(io.open((RADAR_LOG_DIR or ".") .. "/spi-check.txt", "w"))
local function log(s) f:write(os.date("%Y-%m-%d %H:%M:%S ") .. s .. "\n"); f:flush(); WriteToLog(s .. "\n", "green") end
log("PowerOff=" .. tostring(ar1.PowerOff()))
RSTD.Sleep(1000)
log("PowerOn=" .. tostring(ar1.PowerOn(1, 1000, 0, 0)))
f:close()
