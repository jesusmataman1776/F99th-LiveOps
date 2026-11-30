-- F99th all-aircraft telemetry hook. Installation authorized by user.
-- Publishes active aircraft only; never changes missions or server configuration.
local hook = {}
local last = 0
local mission_script = [==[

local stamp = STAMP_PLACEHOLDER

local function jquote(s)
    s = tostring(s or '')
    s = s:gsub('[%z\1-\31]', ' '):gsub('\\', '\\\\'):gsub('"', '\\"')
    return '"' .. s .. '"'
end

local function encode_unit(unit, side)
    if not unit or not unit:isExist() or not unit:isActive() then return nil end
    local group = unit:getGroup()
    if not group then return nil end
    local category = group:getCategory()
    if category ~= Group.Category.AIRPLANE and category ~= Group.Category.HELICOPTER then
        return nil
    end
    local pilot = unit:getPlayerName()
    local is_player = pilot and pilot ~= ''
    if not is_player and not unit:inAir() then return nil end
    if not is_player then pilot = unit:getName() end
    local position = unit:getPosition()
    if not position or not position.p then return nil end
    local point = position.p
    local lat, lon = coord.LOtoLL(point)
    if type(lat) ~= 'number' or type(lon) ~= 'number' then return nil end
    if math.abs(lat) > 90 or math.abs(lon) > 180 then return nil end
    local heading = 'null'
    if position.x and position.x.x and position.x.z then
        local ahead = {x=point.x+position.x.x*100, y=point.y, z=point.z+position.x.z*100}
        local lat2, lon2 = coord.LOtoLL(ahead)
        local lat1r, lat2r = math.rad(lat), math.rad(lat2)
        local delta = math.rad(lon2-lon)
        local radians = math.atan2(math.sin(delta)*math.cos(lat2r), math.cos(lat1r)*math.sin(lat2r)-math.sin(lat1r)*math.cos(lat2r)*math.cos(delta))
        heading = string.format('%.1f', (math.deg(radians) + 360) % 360)
    end
    local velocity = unit:getVelocity()
    local speed = math.sqrt(velocity.x*velocity.x+velocity.z*velocity.z)*1.943844492
    local airborne = unit:inAir() and 'true' or 'false'
    return string.format(
        '{"callsign":%s,"coalition":%s,"aircraft":%s,"lat":%.7f,"lon":%.7f,"altitude_ft":%.0f,"heading_deg":%s,"airborne":%s,"ground_speed_kt":%.1f,"is_player":%s}',
        jquote(pilot), jquote(side == 2 and 'blue' or (side == 1 and 'red' or 'neutral')), jquote(unit:getTypeName()),
        lat, lon, point.y * 3.280839895, heading, airborne, speed, is_player and 'true' or 'false'
    )
end

do
    local rows = {}
    for _, side in ipairs({0, 1, 2}) do
        for _, category in ipairs({Group.Category.AIRPLANE, Group.Category.HELICOPTER}) do
            for _, group in ipairs(coalition.getGroups(side, category) or {}) do
                for _, unit in ipairs(group:getUnits() or {}) do
                    local good, row = pcall(encode_unit, unit, side)
                    if good and row then rows[#rows + 1] = row end
                end
            end
        end
    end
    local weather = env.mission.weather or {}
    local wind = weather.wind and weather.wind.atGround or {}
    local clouds = weather.clouds or {}
    local temperature = weather.season and weather.season.temperature
    local summary = string.format('%s C | wind %s m/s | clouds %s | precipitation %s',
        tostring(temperature or '?'), tostring(wind.speed or '?'),
        tostring(clouds.preset or clouds.density or '?'), ({[0]='none',[1]='rain',[2]='thunderstorm',[3]='snow',[4]='snowstorm'})[clouds.iprecptns or 0] or 'unknown')
    local mission_seconds = timer.getAbsTime() % 86400
    return '{"schema_version":1,"full_scope":true,"mission":' .. jquote(MISSION_PLACEHOLDER) .. ',"stamp":' .. tostring(stamp) .. ',"mission_time_seconds":' .. tostring(mission_seconds) .. ',"weather_summary":' .. jquote(summary) .. ',"aircraft":[' .. table.concat(rows, ',') .. ']}'
end

]==]
-- The simulation state returns data only. The trusted server hook writes files.
local target = [[C:\F99th\LiveOps\telemetry\mission_aircraft.json]]
local last_warning = 0
local function warn(now, message)
    if net and net.log and (now < last_warning or now - last_warning >= 60) then
        last_warning = now
        net.log('[F99th Aircraft] ' .. message)
    end
end

function hook.onSimulationFrame()
    local now = os.time()
    if now >= last and now-last < 5 then return end
    last = now
    if not DCS.isServer() then return end
    local mission = DCS.getMissionFilename() or DCS.getMissionName() or ''
    mission = mission:gsub('\\','/'):match('([^/]+)$') or mission
    mission = mission:gsub('%.miz$', '')
    local code = mission_script:gsub('STAMP_PLACEHOLDER', function() return tostring(now) end)
    code = code:gsub('MISSION_PLACEHOLDER', function() return string.format('%q', mission) end)
    local ok, result, success = pcall(net.dostring_in, 'scripting', code)
    if not ok or success == false or type(result) ~= 'string' or #result > 2000000 then
        warn(now, 'Snapshot unavailable: ok=' .. tostring(ok) ..
            ' success=' .. tostring(success) .. ' type=' .. type(result) ..
            ((not ok or success == false) and (' detail=' .. tostring(result):sub(1, 200)) or ''))
        return
    end
    local parsed_ok, parsed = pcall(net.json2lua, result)
    if not parsed_ok or type(parsed) ~= 'table' or tonumber(parsed.stamp) ~= now or
        parsed.schema_version ~= 1 or parsed.full_scope ~= true or
        parsed.mission ~= mission or type(parsed.aircraft) ~= 'table' then
        warn(now, 'Invalid aircraft snapshot')
        return
    end
    local file, why = io.open(target, 'wb')
    if not file then
        warn(now, 'Unable to open mission_aircraft.json: ' .. tostring(why))
        return
    end
    local saved, write_error = file:write(result)
    local closed, close_error = file:close()
    if not saved or not closed then
        warn(now, 'Unable to save mission_aircraft.json: ' .. tostring(write_error or close_error))
    end
end
DCS.setUserCallbacks(hook)

if net and net.log then net.log('[F99th Aircraft] All-aircraft hook loaded') end
