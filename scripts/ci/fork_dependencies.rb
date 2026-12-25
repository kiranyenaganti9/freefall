# GitHub's dependency-review API returns 403 for forks. Fail closed on any
# declaration change; only source/docs edits and unchanged action refs pass.
require 'open3'
require 'set'
require 'yaml'

def git(*args)
  out, err, status = Open3.capture3('git', *args)
  raise "git failed: #{err}" unless status.success?
  out
end

def source_only?(path)
  return false if File.basename(path) == 'setup.py'
  return true if path.end_with?('.md')
  return true if path.match?(%r{\A(?:src|tests)/.+\.py\z})
  return true if path.match?(%r{\Aapp/(?:Sources|Tests)/.+\.swift\z})
  return true if path.match?(%r{\Aclients/.+/(?:src|tests)/.+\.rs\z})
  path.match?(%r{\A(?:scripts|app/scripts)/.+\.(?:py|sh|rb)\z})
end

def action_refs(text)
  document = YAML.safe_load(text, permitted_classes: [], permitted_symbols: [], aliases: false)
  refs = Set.new
  walk = lambda do |value|
    case value
    when Hash
      value.each do |key, child|
        if key == 'uses'
          raise 'nonliteral action reference' unless child.is_a?(String)
          refs << child
        else
          walk.call(child)
        end
      end
    when Array
      value.each { |child| walk.call(child) }
    end
  end
  walk.call(document)
  refs
end

def workflow?(path)
  path.match?(%r{\A\.github/workflows/[^/]+\.ya?ml\z})
end

def review(base, head)
  raise 'expected full commit IDs' unless [base, head].all? { |s| s&.match?(/\A[0-9a-f]{40}\z/) }
  paths = git('diff', '--name-only', '-z', base, head).split("\0")
  blocked = paths.reject { |path| source_only?(path) || workflow?(path) }
  raise "Dependency declarations or unrecognized files changed: #{blocked.join(', ')}. Review in a repository supporting dependency review." unless blocked.empty?
  refs = [base, head].map do |sha|
    git('ls-tree', '-r', '--name-only', '-z', sha, '--', '.github/workflows').split("\0")
      .select { |path| workflow?(path) }
      .reduce(Set.new) { |all, path| all | action_refs(git('show', "#{sha}:#{path}")) }
  end
  added = refs[1] - refs[0]
  raise "New action dependencies require review: #{added.to_a.join(', ')}" unless added.empty?
  puts 'Fork dependency check passed: no dependency declarations or action versions added or changed.'
end

if $PROGRAM_NAME == __FILE__
  begin
    review(ENV['BASE_SHA'], ENV['HEAD_SHA'])
  rescue StandardError => e
    warn e.message
    exit 1
  end
end
