-- Stop chirping immediately (used when the live viewer closes or times out).
local s = ar1.StopFrame()
WriteToLog("StopFrame status=" .. tostring(s) .. "\n", "green")
