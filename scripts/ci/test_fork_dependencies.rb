require 'minitest/autorun'
require 'tmpdir'
require 'fileutils'
require_relative 'fork_dependencies'

class ForkDependenciesTest < Minitest::Test
  def test_sources_pass
    %w[src/freefall/audio/stt.py tests/test_x.py app/Sources/Core/File.swift
       clients/core/src/lib.rs scripts/ci/fork_dependencies.rb app/scripts/bundle.sh README.md].each do |path|
      assert source_only?(path), path
    end
  end

  def test_manifests_and_unknown_files_fail_closed
    %w[pyproject.toml clients/Cargo.lock app/Package.swift scripts/brain-lock.txt
       src/setup.py .github/actions/test/action.yml new-manifest.json].each do |path|
      refute source_only?(path), path
    end
  end

  def test_yaml_parsing_handles_flow_and_escaped_keys
    assert_equal Set['a/b@old'], action_refs('steps: [{uses: a/b@old}]')
    assert_equal Set['a/b@new'], action_refs('steps: [{"u\u0073es": "a/b@new"}]')
  end

  def test_comments_are_not_dependencies
    assert_equal Set['a/b@old'], action_refs("# uses: a/b@new\nsteps:\n  - uses: a/b@old\n")
  end

  def test_aliases_fail_closed
    assert_raises(Psych::BadAlias) { action_refs("a: &step {uses: a/b@new}\nsteps: [*step]") }
  end

  def test_nonliteral_references_fail_closed
    assert_raises(RuntimeError) { action_refs('steps: [{uses: [a, b]}]') }
  end

  def test_missing_commit_ids_fail_closed
    assert_raises(RuntimeError) { review(nil, nil) }
  end
  def in_repository
    Dir.mktmpdir do |dir|
      Dir.chdir(dir) do
        git('init', '-q')
        FileUtils.mkdir_p('.github/workflows')
        File.write('.github/workflows/test.yml', "steps: [{uses: a/b@old}]\n")
        File.write('README.md', 'base')
        git('add', '.')
        git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.com', 'commit', '-qm', 'base')
        base = git('rev-parse', 'HEAD').strip
        yield base
      end
    end
  end

  def commit_fixture
    git('add', '.')
    git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.com', 'commit', '-qm', 'change')
    git('rev-parse', 'HEAD').strip
  end

  def test_real_git_source_edit_passes
    in_repository do |base|
      File.write('README.md', 'changed')
      assert_output(/Fork dependency check passed/) { review(base, commit_fixture) }
    end
  end

  def test_real_git_new_manifest_is_rejected
    in_repository do |base|
      File.write('pyproject.toml', '[project]')
      assert_raises(RuntimeError) { review(base, commit_fixture) }
    end
  end

  def test_real_git_new_action_is_rejected
    in_repository do |base|
      File.write('.github/workflows/test.yml', 'steps: [{"u\u0073es": "a/b@new"}]')
      assert_raises(RuntimeError) { review(base, commit_fixture) }
    end
  end

end
