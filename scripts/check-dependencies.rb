require "json"
require "yaml"

def require_check(condition, message)
  abort message unless condition
end

def normalized_url(url)
  url.sub(/\.git\z/i, "").downcase
end

def unique_map(entries, label)
  require_check(entries.map(&:first).uniq.size == entries.size, "Duplicate #{label}")
  entries.to_h
end

project_path, manifest_path, swift_lock, xcode_lock = ARGV
require_check(ARGV.size == 4, "Usage: ruby scripts/check-dependencies.rb project.yml manifest.json swift.lock xcode.lock")
project = YAML.safe_load(File.read(project_path)).fetch("packages")
expected = unique_map(project.map do |name, spec|
  version = spec.fetch("exactVersion").to_s
  require_check(version.match?(/\A\d+\.\d+\.\d+\z/), "#{name}: expected an exact release version")
  [normalized_url(spec.fetch("url")), version]
end, "project package URL")
require_check(!expected.empty?, "No project dependencies found")

manifest = JSON.parse(File.read(manifest_path)).fetch("dependencies")
mirrored = unique_map(manifest.map do |dependency|
  source = dependency.fetch("sourceControl").fetch(0)
  url = source.fetch("location").fetch("remote").fetch(0).fetch("urlString")
  version = source.fetch("requirement").fetch("exact").fetch(0)
  [normalized_url(url), version]
end, "Swift manifest URL")
require_check(expected == mirrored, "Package.swift and project.yml disagree: #{mirrored.inspect} != #{expected.inspect}")

def read_pins(path)
  unique_map(JSON.parse(File.read(path)).fetch("pins").map do |pin|
    state = pin.fetch("state")
    require_check(state.fetch("revision").match?(/\A[0-9a-f]{40}\z/i), "Missing immutable revision: #{pin.fetch('identity')}")
    [normalized_url(pin.fetch("location")), state]
  end, "resolved package URL")
end

swift_pins = read_pins(swift_lock)
xcode_pins = read_pins(xcode_lock)
expected.each do |url, version|
  require_check(swift_pins.dig(url, "version") == version, "SwiftPM did not resolve #{url} at #{version}")
  require_check(xcode_pins.dig(url, "version") == version, "Xcode did not resolve #{url} at #{version}")
end
require_check(swift_pins == xcode_pins, "SwiftPM and Xcode resolved different package revisions")
puts "Verified #{expected.size} exact direct dependencies and #{swift_pins.size} identical resolved pins."
