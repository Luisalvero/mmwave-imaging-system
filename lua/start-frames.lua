-- The DCA1000 receiver must already be armed.
local status=ar1.StartFrame()
WriteToLog("Start real radar frames status=" .. tostring(status) .. "\n", "green")
if status ~= 0 then error("Radar frame start failed: " .. tostring(status)) end
