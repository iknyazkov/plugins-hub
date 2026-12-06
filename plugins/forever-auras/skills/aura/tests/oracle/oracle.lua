-- Oracle for the Python import-string codec.
--
-- Decodes a ForeverAuras import string with the addon's own Lua libraries
-- (LibDeflate + LibSerialize, loaded read-only from the installed addon) exactly
-- like the game does, then prints a canonical one-line dump of the result. Two
-- strings that decode to the same data, including shared tables, produce the same
-- dump, so the dump of an original string can be compared with the dump of a
-- string that Python re-encoded.
--
-- usage: luajit oracle.lua <foreverauras_addon_dir> <import-string-file>
-- exit code 0 on success; 1 with a message on stderr on any failure.
--
-- Dump format (no line breaks):
--   table   t<id>{[<key>]=<value>,...}   keys sorted: booleans, numbers, strings, tables
--          t<id>                        a table that was already dumped (shared table);
--                                       ids are assigned in first-visit order
--   string  #<byte length>:"<escaped>"  \\ and \" escaped, other bytes outside 0x20..0x7E
--                                       as \ddd
--   number  %.17g
--   boolean true / false
-- Array parts are printed like any other entry ([1]=v, [2]=v, ...).
-- Tables used as keys are ordered by first encounter; cyclic tables are rejected.

local addon_dir, input_path = arg[1], arg[2]

local function fail(message)
  io.stderr:write("oracle: " .. tostring(message) .. "\n")
  os.exit(1)
end

local function readfile(path)
  local file, err = io.open(path, "rb")
  if not file then fail("cannot read " .. path .. ": " .. tostring(err)) end
  local data = file:read("*a")
  file:close()
  return data
end

------------------------------------------------------------------------------- canonical dump
local TYPE_ORDER = { boolean = 1, number = 2, string = 3, table = 4 }

local function escape(s)
  s = s:gsub("\\", "\\\\"):gsub('"', '\\"')
  s = s:gsub("[%z\1-\31\127-\255]", function(c) return ("\\%03d"):format(c:byte()) end)
  return s
end

local ids, dumped, in_progress, counter = {}, {}, {}, 0

local function dump(value)
  local kind = type(value)
  if kind == "table" then
    if in_progress[value] then error("cyclic table: the oracle dump needs a tree") end
    local id = ids[value]
    if id and dumped[value] then return "t" .. id end
    if not id then
      counter = counter + 1
      id = counter
      ids[value] = id
    end
    in_progress[value] = true
    local keys = {}
    for k in pairs(value) do keys[#keys + 1] = k end
    for _, k in ipairs(keys) do -- table keys need an id before they can be sorted
      if type(k) == "table" and not ids[k] then
        counter = counter + 1
        ids[k] = counter
      end
    end
    table.sort(keys, function(a, b)
      local ta, tb = type(a), type(b)
      if ta ~= tb then return TYPE_ORDER[ta] < TYPE_ORDER[tb] end
      if ta == "boolean" then return (not a) and b end
      if ta == "table" then return ids[a] < ids[b] end
      return a < b
    end)
    local parts = {}
    for i, k in ipairs(keys) do parts[i] = "[" .. dump(k) .. "]=" .. dump(value[k]) end
    in_progress[value] = nil
    dumped[value] = true
    return "t" .. id .. "{" .. table.concat(parts, ",") .. "}"
  elseif kind == "string" then
    return "#" .. #value .. ":\"" .. escape(value) .. "\""
  elseif kind == "number" then
    return ("%.17g"):format(value)
  elseif kind == "boolean" then
    return tostring(value)
  end
  error("unexpected value of type " .. kind)
end

------------------------------------------------------------------------------- addon libraries
-- Minimal LibStub, enough for the two libraries to register themselves.
local function load_libs()
  local deflate_path = addon_dir .. "/Libs/LibDeflate/LibDeflate.lua"
  local serialize_path = addon_dir .. "/Libs/LibSerialize/LibSerialize.lua"
  for _, path in ipairs({ deflate_path, serialize_path }) do
    local file = io.open(path, "rb")
    if not file then fail("addon file not found: " .. path) end
    file:close()
  end
  LibStub = { libs = {} }
  function LibStub:NewLibrary(major, minor)
    local record = self.libs[major]
    if record and record.minor >= minor then return nil end
    local lib = record and record.lib or {}
    self.libs[major] = { lib = lib, minor = minor }
    return lib, record and record.minor
  end
  function LibStub:GetLibrary(major)
    local record = self.libs[major]
    if record then return record.lib, record.minor end
    return nil, nil
  end
  dofile(deflate_path)
  dofile(serialize_path)
  -- Transmission.lua uses the addon's private copy, not whatever LibStub hands out.
  return LibStub:GetLibrary("LibDeflate"), _G.ForeverAurasLibSerialize
end

-- Transmission.lua StringToTable(inString, fromChat = true), version >= 2 branch.
local function string_to_table(lib_deflate, lib_serialize, text)
  text = text:match("^%s*(.-)%s*$")
  local _, encode_version, encoded = text:match("^!([FW]A):(%d+)!(.+)$")
  if not encode_version then
    fail("prefix match failed: not a '!WA:N!' / '!FA:N!' import string")
  end
  encode_version = tonumber(encode_version)
  if encode_version < 2 then fail("legacy import string version " .. encode_version) end
  local decoded = lib_deflate:DecodeForPrint(encoded)
  if not decoded then fail("LibDeflate:DecodeForPrint failed") end
  local decompressed = lib_deflate:DecompressDeflate(decoded)
  if not decompressed then fail("LibDeflate:DecompressDeflate failed") end
  local ok, value = lib_serialize:Deserialize(decompressed)
  if not ok then fail("LibSerialize:Deserialize failed: " .. tostring(value)) end
  if type(value) ~= "table" then fail("top-level value is a " .. type(value) .. ", not a table") end
  return value
end

local function main()
  if not addon_dir or not input_path then
    fail("usage: luajit oracle.lua <foreverauras_addon_dir> <import-string-file>")
  end
  local lib_deflate, lib_serialize = load_libs()
  if not lib_deflate or not lib_serialize then fail("addon libraries did not register") end
  local value = string_to_table(lib_deflate, lib_serialize, readfile(input_path))
  io.write(dump(value), "\n")
end

local ok, err = xpcall(main, function(e) return tostring(e) .. "\n" .. debug.traceback() end)
if not ok then fail(err) end
